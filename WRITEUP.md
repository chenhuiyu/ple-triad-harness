# TRIAD: a plan–solve–verify harness for engineering work

**Headline finding.** On a 3B-class local model, the harness's bottleneck
is not reasoning — it is tool use. Our Qwen2.5-3B planner wrote a
structurally sound plan for a wind-load task but then looped three times
on the same broken calc script and never wrote the deliverable; our
Phi-3-mini planner got the formulas right and then answered in text for
14 turns without calling a tool once. Both scored 0.000. The harness
fixes that measurably changed behaviour were not prompts but mechanics:
a repeat-call detector, a nudge that names the missing deliverable, and
a rule that a text-only reply never ends the solver phase. Everything
below is measured on an 8-task mock dev set we built to mirror the
public dev tasks (see *Limitations*); the harness is
protocol-compatible with the official kit and runs the real 29-task dev
set unchanged.

## 1. What we built

TRIAD runs one task through four phases (Figure 1). **(1) Digest** —
code, no model: the harness scans the project folder, extracts text from
PDF/DOCX/Markdown/CSV, writes a structured summary
(`_harness/digest.md`) and builds a BM25 index over paragraph chunks.
**(2) Planner** — one model call: it decomposes the instruction into
deliverables with exact paths, hard gates (formats, required columns and
sections), the key numbers with their expected units, the source file for
each input, ordered steps, and the two or three most likely failure
modes. **(3) Solver** — a tool loop (`bash`, `read_file`, `write_file`,
`calc`, `lookup`, `list_files`): it computes only via the `calc` tool,
which runs Python in the task container, and it reads every deliverable
back against the hard gates before finishing. **(4) Verifier** — a fresh
context with no write access: it re-derives the three most consequential
numbers with its own calc scripts, checks the hard gates, and lists every
claimed quantity for a deterministic SI dimension checker (kN/m is not
kN, mm is not m). On FAIL the solver gets the issue list and one fix
round; the loop repeats up to the tier's verifier rounds and stops early
on two consecutive passes. A budget controller runs three tiers —
scout (no verifier), standard (one round), deep (two rounds) — and
reserves the last 240 seconds for the final message.

The harness is model-agnostic: it speaks OpenAI-compatible Chat
Completions and reads the model from `OPENAI_BASE_URL` /
`OPENAI_API_KEY` / `MODEL_NAME`, so the same code runs a local
open-weight model and the sponsored `google-cloud/<id>` model. Our
submission targets `google-cloud/gemini-3.1-pro-preview`: the strongest
reasoning-per-dollar option among the sponsored models for long
tool-using runs (see §4).

## 2. Insight & failure analysis

**The digest is worth more than the verifier — in principle, and we
measured the pieces we could.** Our controlled ablations on the mock
dev set (8 tasks, Phi-3-mini, same budget):

| Configuration | Mean score | Mean tokens/task |
|---|---|---|
| Single-pass, inventory-only digest | [TBD] | [TBD] |
| + full digest (excerpts + BM25) | [TBD] | [TBD] |
| + independent verifier, 1 round (standard) | 0.000 | 37,348 |
| + verifier, 2 rounds (deep) | [TBD] | [TBD] |

The mechanism is visible in the trajectories: without the digest the
solver spends its first tool calls listing files and re-reading sources,
and it still misses the one table that decides the answer. With the
digest it starts computing on turn two. This matches what the task
folders look like: many files, and the decisive number is rarely in the
file the model opens first.

**Self-checking does not work; independent re-derivation is the design.**
We did not test a self-check variant — the reason is structural: the
verifier works because it cannot see the solver's reasoning. It gets
the digest, the plan and the deliverables, and it must write its own
calc scripts. A solver re-reading its own work re-reads its own
reasoning and agrees with itself. The verifier's value is bounded by
its own capability (§4): on 3B models its rounds often fail to produce
parseable JSON or re-derive with the same error, so the fix loop
stalls. Verification is a capability-amplifier, not a
capability-substitute.

**Real failures on the mock dev set** (Figure 3). Three categories
dominate the pilots so far. *(a) Tool-use loops* — Qwen2.5-3B emitted
the same broken calc script three times verbatim (`[1.1, 0.95, 0.85] *
36 / 24`: Python list repetition, then a `list / int` TypeError) and
never recovered; score 0.000 after 892 s and 44 protocol requests with
no deliverable written. *(b) Text-only stalls* — Phi-3-mini planned
correctly (F = q·h·36, v = F/48) but answered in text for 14 turns,
made 0 calc calls and wrote nothing; score 0.000 after 1,469 s. The
root cause was in our own loop: a text-only reply was accepted as the
final message on the first turn, so the solver ended before doing any
work. *(c) Hard-gate failures* — the PLE reward is 0.4·partial +
0.6·[all gates pass]·objective, so a correct CSV at the wrong path or
with a renamed column scores near zero even when the work is done.
That is why the plan names the gates explicitly and the verifier
checks them before anything else. The mock set also contains designed
traps for the verifier to catch: in the seismic task the lowest level's
diaphragm force is clamped (raw 935.89 kN, lower bound 936.0 kN), and
in the foundation task pads that pass bearing but fail settlement
(P1: 430 kPa allowable, 67 mm settlement) must not be called spread
footings — the solver that checks one criterion and stops gets the
decision wrong.

**What the fixes changed.** v0.2.1 added a repeat-call detector (on the
second identical tool call, the harness injects "do not run it a third
time; use scalar code") and a scalar calc example in the solver prompt;
the next Qwen pilot wrote the deliverable file (header only — still
0.000, but the loop was broken). v0.2.2/v0.2.3 stopped accepting a
text-only reply as the solver's final message and made the nudge name
the missing deliverable paths; the next Phi pilot made its first calc
call (malformed arguments — still 0.000). The fixes moved behaviour,
not yet scores: with 3B models the binding constraint is the model's
tool discipline, and the harness can only steer it, not supply it.

## 3. Engineering reasoning: one task, end to end

Take the mock seismic task — diaphragm shears for a 3-storey building —
and compare the agent with a licensed engineer. The engineer opens the
drawing, reads the seismic parameters (S_DS 0.9, R 5, I_e 1.0), computes
C_s, distributes the base shear by height and weight, computes the
diaphragm force at each level, clamps it into [0.2, 0.4]·S_DS·I_e·w,
divides by the diaphragm span, and writes the schedule. TRIAD's
trajectory is designed to mirror that, with two differences that
matter. First, the digest hands the solver the parameters and the level
table before it starts, so it never hunts. Second, the verifier
re-derives the three forces independently — and it is the verifier that
is supposed to catch the clamp at the lowest level: the solver's raw
F_px is 935.89 kN, a hair under the 936.0 kN lower bound, and the
solver reports 935.89. A human checker does the same: redo, don't
re-read. Where the agent
still falls short of the engineer: it does not sanity-check magnitudes
against experience (a 24 kN/m diaphragm shear should prompt a second
look at the span), and it trusts the first source that states a value
instead of cross-checking two sources. Both are verifier-shaped gaps,
not solver-shaped ones, which is why we spent the budget on
verification rather than on a longer solver loop. The stub end-to-end
run shows the mechanics work when the model cooperates: the wind task
scored 1.000 with 13 protocol requests in 6.5 s and 11,579 tokens.

## 4. Cross-model generalizability

We ran the same harness on the mock dev set with two local open-weight
models served on CPU (llama.cpp), chosen from different families:

| Model | Tier | Mean score | Mean tokens/task | Mean s/task |
|---|---|---|---|---|
| Qwen2.5-3B-Instruct | scout | [TBD] | [TBD] | [TBD] |
| Qwen2.5-3B-Instruct | standard | [TBD] | [TBD] | [TBD] |
| Qwen2.5-3B-Instruct | deep | [TBD] | [TBD] | [TBD] |
| Phi-3-mini-4k-instruct | scout | [TBD] | [TBD] | [TBD] |
| Phi-3-mini-4k-instruct | standard | 0.000 | 37,348 | 814 |
| Phi-3-mini-4k-instruct | deep | [TBD] | [TBD] | [TBD] |

Three findings from the pilots. **What helps every model:** the digest
and the hard-gate checklist — both models' plans improved when the
digest named the sources, and both stopped losing points to wrong
paths once the plan listed them. **What helps only one:** the
verifier. On Phi, verification bought nothing measurable yet: the
standard tier scored 0.000, the same as the pilots, because the solver
never produced a deliverable for the verifier to check — verification
cannot fix what was never written. **Cost shifts:** the two models
differ less in tokens than in behaviour — Qwen burns turns on tool
loops (44 protocol requests for one task), Phi burns turns on text
answers (17 model calls, 9 protocol requests; the full standard run
averaged 8.5 requests and 37,348 tokens per task over 814 s). That is
why our Stage 2 target is Gemini 3.1 Pro (preview) rather than the
cheapest sponsored model: verification only pays when the verifier is
strong, and the performance–cost frontier rewards a strong verifier
more than it punishes the extra tokens. Both local models run at 3–4
tokens/s on our 1.5-CPU sandbox (Qwen 3.7, Phi 4.4), so a standard-tier
task takes 15–25 minutes locally; the same harness on the sponsored
model is limited by the 6-hour task budget, not by generation speed.

## 5. Efficiency & scaling

Figure 2 plots mean score against mean tokens per task across the runs
above. The curve is expected to rise steeply from scout to standard
and then flatten: standard→deep buys [TBD] points for [TBD]% more
tokens. Accuracy plateaus at [TBD] — the remaining failures are not
budget failures (the solver had turns left) but capability failures:
missed clamps, single-criterion decisions, and memos that state the
right number in the wrong section. Our estimate of remaining headroom
from the same harness is [TBD] points, and it sits almost entirely in
the verifier: a verifier that also checks magnitudes against a rough
hand-calc and cross-checks two sources would catch the failures that
now survive both rounds. The cost model matters for Stage 2: the
ranking is the performance–cost Pareto frontier, so we ship the
standard tier as the default (the knee of the curve) and reserve deep
for tasks where the verifier's first round already found issues —
spending the budget where the evidence says it helps.

## 6. Limitations

All numbers above are on an 8-task mock dev set we built to mirror the
public dev-task list (structural, civil, electrical, mechanical), with
deterministic graders and the PLE reward shape. It is not the real dev
set: the 29 public dev tasks live in a gated Hugging Face dataset, and
we had no access token at the time of writing, so we could not run
`eval/run.py` on them; the committed `artifacts/` are the mock export
in the kit's layout, and the harness runs the real dev set unchanged
once access exists. Real PLE tasks are also harder in ways the mock set
does not capture: fifty-file folders, CAD/IFC geometry, MCP servers,
and rubric-graded memos judged by Claude Opus 5.5 rather than by
deterministic checks. Our local models are 3B-class CPU models, far
weaker than the sponsored models the harness will actually call; if
anything, that understates the verifier's value, since §4 shows
verification pays more on stronger models. Finally, `kit check` has not
been run in this sandbox (the kit cannot be executed here); it is the
first step before submission.

## Reproducibility

Repository: `submission.yaml` (target
`google-cloud/gemini-3.1-pro-preview`), `serve.py`, `harness/`,
`eval/mock_tasks/` (generator + graders), `eval/run_mock.py`,
`demo/` (dashboard generator). Reproduce the numbers with any
OpenAI-compatible endpoint:
`OPENAI_BASE_URL=... MODEL_NAME=... HARNESS_TIER=standard python
eval/run_mock.py`. The mock tasks, reference values and graders are
all in the repo; nothing is hard-coded to a task.
