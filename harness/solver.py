# Copyright 2026 Huiyu Chen
#
# Licensed under the MIT License. See LICENSE in the repository root.

"""TRIAD pipeline: plan -> solve -> verify -> fix.

One task runs through four phases:

1. **Digest** (code, no model): :mod:`harness.digest` turns the project
   folder into a structured digest + BM25 index.
2. **Planner** (one model call): decomposes the instruction into
   deliverables, hard gates, key numbers with units, sources, steps, risks.
3. **Solver** (tool-calling loop): reads the plan and digest, computes only
   via the ``calc`` tool (executed Python in the task container), writes the
   deliverables, reads them back against the hard gates.
4. **Verifier** (fresh context, no write access): re-derives the three most
   consequential numbers with its own calc scripts, checks hard gates, and
   lists every claimed quantity for the deterministic unit checker in
   :mod:`harness.units`. On FAIL the solver gets the issue list and one fix
   round; the loop repeats up to the tier's verifier rounds and stops early
   on two consecutive passes.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from typing import Any

from . import bridge, budget as budget_mod, digest as digest_mod, llm, prompts
from .units import check_quantities, parse_unit

RESULT_CHARS = 20_000
CUT_KEEP = 1_000
MAX_NUDGES = 3


def _tool(name: str, description: str, **params: str) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {k: {"type": v} for k, v in params.items()},
                "required": list(params),
            },
        },
    }


SOLVER_TOOLS = [
    _tool("bash", "Run a bash command (120 s limit) in the task container.",
          command="string"),
    _tool("read_file", "Read a text file from the task container.",
          path="string"),
    _tool("write_file", "Create or overwrite a file; parent folders are created.",
          path="string", content="string"),
    _tool("calc", "Run Python code in the task container and return its "
          "output. Use for EVERY calculation; print the results.",
          code="string"),
    _tool("lookup", "Search the project digest for a passage by keywords.",
          query="string"),
    _tool("list_files", "List the project files in the task container."),
]

VERIFIER_TOOLS = [t for t in SOLVER_TOOLS if t["function"]["name"] != "write_file"]


def _clip(text: str) -> str:
    if len(text) <= RESULT_CHARS:
        return text
    half = RESULT_CHARS // 2
    return (f"{text[:half]}\n[... {len(text) - RESULT_CHARS} characters cut"
            f" ...]\n{text[-half:]}")


class Runner:
    """Per-task state: session, digest, plan, telemetry."""

    def __init__(self, session: bridge.Session, tier: budget_mod.Tier):
        self.session = session
        self.tier = tier
        self.digest_ctx: dict[str, Any] | None = None
        self.plan_text = ""
        self.expected_units: dict[str, str] = {}
        self.calc_n = 0
        self.record: dict[str, Any] = {
            "session": session.session_id,
            "tier": tier.name,
            "model": llm.MODEL,
            "phases": {},
            "model_calls": [],
            "tool_calls": [],
            "verifier_rounds": [],
            "unit_findings": [],
            "started_at": time.time(),
        }

    async def log(self, text: str) -> None:
        await self.session.log(f"[triad] {text}")

    def _track_call(self, usage: dict[str, int], phase: str) -> None:
        self.record["model_calls"].append({"phase": phase, **usage})
        asyncio.create_task(self.session.usage(
            llm.MODEL, usage["input_tokens"], usage["output_tokens"],
            usage["cache_read_tokens"]))

    async def run_tool(self, fn: dict[str, Any]) -> str:
        """Execute one model-requested tool in the task container."""
        name = fn["name"]
        try:
            args = json.loads(fn["arguments"] or "{}")
            if not isinstance(args, dict):
                raise ValueError("arguments are not a JSON object")
        except (ValueError, TypeError):
            return "error: the arguments are not a JSON object; send the call again"
        self.record["tool_calls"].append(
            {"name": name, "args": str(args)[:300]})
        session = self.session
        try:
            if name == "bash":
                result = await session.exec(str(args["command"]))
                return _clip(f"exit code {result['exit_code']}\n{result['output']}")
            if name == "read_file":
                return _clip(await session.read_text(str(args["path"])))
            if name == "write_file":
                size = await session.write_file(str(args["path"]),
                                                str(args["content"]))
                return f"wrote {size} bytes to {args['path']}"
            if name == "calc":
                self.calc_n += 1
                path = f"_harness/calc_{self.calc_n}.py"
                await session.write_file(path, str(args["code"]))
                result = await session.exec(f"python3 {path}", timeout_sec=120)
                out = result["output"]
                return _clip(f"exit code {result['exit_code']}\n{out}")
            if name == "lookup":
                bm25 = self.digest_ctx["bm25"] if self.digest_ctx else None
                if bm25 is None:
                    return "error: no digest index yet"
                return _clip(digest_mod.lookup(bm25, str(args["query"])))
            if name == "list_files":
                result = await session.exec(
                    "find . -type f -not -path './_harness/*' | sort | head -200",
                    timeout_sec=60)
                return _clip(result["output"])
            return f"error: there is no tool named {name}"
        except (bridge.TaskError, KeyError, ValueError) as exc:
            return f"error: {type(exc).__name__}: {exc}"

    async def _shorten(self, messages: list[dict[str, Any]]) -> bool:
        """Truncate the older half of long tool results (context-full recovery)."""
        long_idx = [n for n, m in enumerate(messages)
                    if m.get("role") == "tool" and len(m.get("content", "")) > 2 * CUT_KEEP]
        if not long_idx:
            return False
        for n in long_idx[:max(1, len(long_idx) // 2)]:
            messages[n]["content"] = (messages[n]["content"][:CUT_KEEP]
                                      + "\n[... cut to save context]")
        await self.log(f"context full: cut {len(long_idx)} old tool results")
        return True

    async def _loop(self, messages: list[dict[str, Any]],
                    tools: list[dict[str, Any]], phase: str,
                    max_turns: int, require_tool_note: str = "") -> str:
        """Generic tool-calling loop; returns the model's final text."""
        nudges, head = 0, ""
        seen_calls: dict[str, int] = {}
        for _ in range(max_turns):
            left = self.session.time_left()
            wrap_up = left is not None and left < budget_mod.WRAP_UP_SEC
            if wrap_up and messages[-1:] != [{"role": "user",
                                              "content": prompts.WRAP_UP}]:
                messages.append({"role": "user", "content": prompts.WRAP_UP})
            try:
                reply = await llm.chat(
                    messages, tools=tools,
                    tool_choice="none" if wrap_up else "auto",
                    max_tokens=self.tier.max_tokens_per_call,
                    timeout=None if left is None else max(60.0, left - 60),
                )
            except llm.ContextFull:
                if await self._shorten(messages):
                    continue
                raise
            except asyncio.TimeoutError:
                continue
            self._track_call(reply.usage, phase)
            text = head + (reply.content or "")
            if text:
                self.session.final_message = text
            if wrap_up or not reply.tool_calls:
                if wrap_up:
                    return self.session.final_message
                # A text-only answer ends the phase for the verifier (its
                # job is a JSON verdict), but NOT for the solver: a model
                # that answers in text (Phi-3 pilot: first reply accepted
                # as "done", 0 deliverables) must be nudged to call a tool
                # instead, for as many turns as the tier allows.
                if not require_tool_note and (
                        (reply.content and not nudges)
                        or nudges >= MAX_NUDGES):
                    return self.session.final_message
                nudges += 1
                head = text
                messages.append({"role": "assistant",
                                 "content": reply.content or ""})
                # Small models answer in text and never write the file
                # (Phi-3 pilot: 14 turns, 0 deliverables). Be explicit: a
                # text summary is not a deliverable, the next message must
                # be a tool call.
                nudge = ("Continue the task, and finish with your summary.")
                if require_tool_note:
                    nudge = (
                        "Your last reply had NO tool call, so nothing was "
                        "done. A text summary does NOT complete the task. "
                        f"{require_tool_note} Your next message MUST be "
                        "exactly one tool call (calc, then write_file).")
                messages.append({"role": "user", "content": nudge})
                continue
            nudges, head = 0, ""
            if reply.native_tools and reply.raw:
                # Echo the provider's message verbatim: some endpoints
                # (Gemini) refuse a tool call returned without its thought
                # signature, which lives in the provider's own fields.
                messages.append(reply.raw)
            else:
                messages.append({"role": "assistant",
                                 "content": reply.content or "",
                                 "tool_calls": [
                                     {"id": c["id"], "type": "function",
                                      "function": {"name": c["name"],
                                                   "arguments": c["arguments"]}}
                                     for c in reply.tool_calls]})
            for call in reply.tool_calls:
                await self.log(f"{phase}: {call['name']} "
                               f"{call['arguments'][:160]}")
                content = await self.run_tool(call)
                messages.append({"role": "tool", "tool_call_id": call["id"],
                                 "content": content})
                # Small models perseverate: the same broken calc script was
                # re-emitted verbatim 3x on the wind task (Qwen2.5-3B pilot).
                # Name the repeat explicitly and steer to a different approach
                # instead of burning turns on identical calls.
                sig = call["name"] + "\n" + " ".join(
                    call["arguments"].split())
                seen_calls[sig] = seen_calls.get(sig, 0) + 1
                if seen_calls[sig] == 2:
                    messages.append({
                        "role": "user",
                        "content": (
                            "You just ran this exact call twice. Do NOT run "
                            "it a third time. Change approach: use simple "
                            "scalar Python (one number per line, e.g. "
                            "`q = 1.10; h = 1.8; L = 36; F = q*h*L; "
                            "print(F)`), never list arithmetic, print every "
                            "intermediate value, and then write the "
                            "deliverable file with the numbers you have.")})
            if left is not None:
                messages[-1]["content"] += (
                    f"\n[{int(self.session.time_left() // 60)} minutes left]")
        return self.session.final_message or "(stopped: turn limit)"

    def _short_digest(self, chars: int = 8_000) -> str:
        """Compact digest for the first model message (full digest is on disk)."""
        if not self.digest_ctx:
            return ""
        lines = ["## Project files", ""]
        for f in self.digest_ctx["files"]:
            lines.append(f"- `{f['path']}` ({f.get('size', '?')} bytes)")
        lines += ["", "## Key excerpts", ""]
        for f in self.digest_ctx["files"]:
            text = f.get("text", "")
            if text and not text.startswith("[binary"):
                lines.append(f"### {f['path']}\n{text[:600]}")
        return "\n".join(lines)[:chars]

    @staticmethod
    def _parse_deliverables(plan: str) -> list[str]:
        """Pull ``/app/...`` deliverable paths out of the plan."""
        paths = []
        for m in re.finditer(r"`?(/app/[A-Za-z0-9_./-]+)`?", plan):
            if m.group(1) not in paths:
                paths.append(m.group(1))
        return paths

    @staticmethod
    def _parse_expected_units(plan: str) -> dict[str, str]:
        """Pull ``name: unit`` pairs out of the plan's KEY NUMBERS section."""
        section = plan
        m = re.search(r"KEY NUMBERS(.*?)(?:\n\d+\.\s|\Z)", plan, re.S | re.I)
        if m:
            section = m.group(1)
        expected: dict[str, str] = {}
        for line in section.splitlines():
            match = re.match(r"\s*[-*]?\s*([^:\n]{2,60}):\s*([^\n]{1,60})", line)
            if not match:
                continue
            name, rest = match.group(1).strip(), match.group(2).strip()
            unit = rest.split()[0].strip(".,;()") if rest.split() else ""
            if parse_unit(unit) is not None:
                expected[name] = unit
        return expected

    async def plan(self, digest_short: str) -> str:
        """Phase 2: one planner call; writes _harness/plan.md."""
        started = time.time()
        messages = [
            {"role": "system", "content": prompts.PLANNER_SYSTEM},
            {"role": "user", "content":
             f"TASK:\n{self.session.instruction}\n\n"
             f"PROJECT DIGEST:\n{digest_short}"},
        ]
        reply = await llm.chat(messages, tools=None,
                               max_tokens=self.tier.max_tokens_per_call)
        self._track_call(reply.usage, "plan")
        self.plan_text = reply.content or ""
        self.expected_units = self._parse_expected_units(self.plan_text)
        try:
            await self.session.write_file("_harness/plan.md", self.plan_text)
        except bridge.TaskError:
            pass
        self.record["phases"]["plan"] = {
            "seconds": round(time.time() - started, 1),
            "expected_units": self.expected_units,
        }
        await self.log(f"plan ready: {len(self.expected_units)} key numbers "
                       f"with units")
        return self.plan_text

    async def solve_phase(self, digest_short: str,
                          fix_issues: list[str] | None = None) -> str:
        """Phase 3 (or a fix round): the solver loop."""
        started = time.time()
        system = (prompts.FIX_SYSTEM if fix_issues else
                  prompts.SOLVER_SYSTEM.format(workdir=self.session.workdir))
        user = (f"Fix these verifier issues:\n"
                + "\n".join(f"- {i}" for i in fix_issues)
                + f"\n\nPLAN:\n{self.plan_text}\n\nDIGEST:\n{digest_short}"
                if fix_issues else
                f"TASK:\n{self.session.instruction}\n\n"
                f"PLAN:\n{self.plan_text}\n\n"
                f"DIGEST:\n{digest_short}\n\n"
                f"Start by reading _harness/plan.md and _harness/digest.md.")
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": user}]
        turns = (self.tier.max_fix_turns if fix_issues
                 else self.tier.max_solver_turns)
        deliverables = self._parse_deliverables(self.plan_text)
        note = ("The deliverables that must exist are: "
                + ", ".join(deliverables) + "."
                if deliverables else "")
        text = await self._loop(messages, SOLVER_TOOLS,
                                "fix" if fix_issues else "solve",
                                max_turns=turns, require_tool_note=note)
        self.record["phases"]["fix" if fix_issues else "solve"] = {
            "seconds": round(time.time() - started, 1)}
        return text

    async def verify_phase(self, digest_short: str) -> dict[str, Any]:
        """Phase 4: independent verifier (fresh context, no write access)."""
        started = time.time()
        listing = await self.session.exec(
            "find . -type f -not -path './_harness/*' -newer _harness/plan.md "
            "2>/dev/null | sort | head -50; ls -la",
            timeout_sec=60)
        messages = [
            {"role": "system", "content": prompts.VERIFIER_SYSTEM},
            {"role": "user", "content":
             f"TASK:\n{self.session.instruction}\n\n"
             f"PLAN:\n{self.plan_text}\n\n"
             f"FILES IN THE CONTAINER NOW:\n{listing['output'][:4000]}\n\n"
             f"DIGEST:\n{digest_short}\n\n"
             "Read the deliverables, re-derive the three most consequential "
             "numbers with calc, and reply with the JSON verdict."},
        ]
        text = await self._loop(messages, VERIFIER_TOOLS, "verify",
                                max_turns=self.tier.max_solver_turns)
        verdict: dict[str, Any] = {"verdict": "UNKNOWN", "issues": [],
                                   "raw": text[:4000]}
        try:
            start = text.index("{")
            end = text.rindex("}") + 1
            parsed = json.loads(text[start:end])
            if isinstance(parsed, dict):
                verdict.update(parsed)
        except (ValueError, IndexError):
            verdict["issues"] = ["verifier did not return parseable JSON"]
        # Deterministic unit check on the verifier's claimed quantities.
        quantities = verdict.get("quantities") or []
        if isinstance(quantities, list):
            findings = check_quantities(quantities, self.expected_units)
            self.record["unit_findings"] = findings
            for f in findings:
                if f["ok"] is False:
                    verdict.setdefault("issues", []).append(
                        f"UNIT MISMATCH: {f['name']} is in {f['unit']} — "
                        f"{f['detail']}")
                    verdict["verdict"] = "FAIL"
        verdict["seconds"] = round(time.time() - started, 1)
        self.record["verifier_rounds"].append(
            {k: v for k, v in verdict.items() if k != "raw"})
        await self.log(f"verify: {verdict.get('verdict')} "
                       f"({len(verdict.get('issues') or [])} issues)")
        return verdict


async def solve(session: bridge.Session) -> str:
    """Run the full TRIAD pipeline for one task; return the final message."""
    tier = budget_mod.choose_tier(session.time_left())
    runner = Runner(session, tier)
    session.record = runner.record  # type: ignore[attr-defined]
    started = time.time()
    try:
        await runner.log(f"tier={tier.name} model={llm.MODEL}")
        # Phase 1: digest (code, no model). TRIAD_DIGEST=inventory runs the
        # ablation where the digest holds only the file inventory.
        digest_full = os.environ.get("TRIAD_DIGEST", "full") != "inventory"
        digest_ctx = await digest_mod.build_digest(session, full=digest_full)
        runner.digest_ctx = digest_ctx
        digest_short = runner._short_digest()
        runner.record["phases"]["digest"] = {
            "files": len(digest_ctx["files"]),
            "chunks": len(digest_ctx["chunks"]),
        }
        # Phase 2: plan.
        await runner.plan(digest_short)
        # Phase 3: solve.
        final = await runner.solve_phase(digest_short)
        # Phase 4: verify + fix rounds.
        consecutive_passes = 0
        if tier.verifier_rounds > 0:
            for round_no in range(tier.verifier_rounds):
                verdict = await runner.verify_phase(digest_short)
                if verdict.get("verdict") == "PASS":
                    consecutive_passes += 1
                    if consecutive_passes >= 2 or round_no == tier.verifier_rounds - 1:
                        break
                    # One more pass only confirms; skip if budget is thin.
                    break
                issues = [str(i) for i in (verdict.get("issues") or [])]
                if not issues or round_no == tier.verifier_rounds - 1:
                    break
                await runner.log(f"fix round {round_no + 1}: {len(issues)} issues")
                final = await runner.solve_phase(digest_short, fix_issues=issues)
                consecutive_passes = 0
        # Final message: solver summary + verification note.
        rounds = runner.record["verifier_rounds"]
        note = ""
        if rounds:
            last = rounds[-1]
            note = (f"\n\nIndependent verification: {last.get('verdict')} "
                    f"({len(last.get('issues') or [])} issues in the last "
                    f"round; {len(rounds)} round(s) total).")
        final = (final or "(no summary produced)") + note
        session.final_message = final
        runner.record["phases"]["total_seconds"] = round(time.time() - started, 1)
        runner.record["final_message"] = final[:2000]
        return final
    except bridge.Cancelled:
        return session.final_message or "(stopped: time is up)"
    except Exception as exc:  # never crash the socket: report, keep files
        await runner.log(f"harness error: {type(exc).__name__}: {exc}")
        if session.final_message:
            return session.final_message
        raise
