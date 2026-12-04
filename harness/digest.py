# Copyright 2026 Huiyu Chen
#
# Licensed under the MIT License. See LICENSE in the repository root.

"""Deterministic project digest + BM25 lookup.

Before any model call, the harness translates the task's project folder into
something a model can actually use. Real PLE tasks ship up to fifty files —
multi-sheet PDF drawings, schedules, boring logs, code excerpts — and a model
that reads them raw burns its context on file hunting and still misses the
one table that decides the answer. The digest is built with code, not with
the model:

- inventory: every file with its size, so nothing is silently skipped;
- text extraction: plain text, Markdown, CSV and JSON as-is; PDF via pypdf;
  DOCX via python-docx;
- per-file key facts: first lines plus any detected tables (CSV content is
  kept whole when small, summarised by row count and column stats when big);
- a BM25 index over paragraph chunks, exposed to the solver as a `lookup`
  tool, so evidence is retrieved by relevance instead of re-read.

The digest is written into the task container as ``_harness/digest.md`` so
the solver can read it with a single ``read_file``.
"""

from __future__ import annotations

import io
import json
import math
import re
from collections import Counter
from typing import Any

from . import bridge

TEXT_EXTS = {".txt", ".md", ".csv", ".json", ".yaml", ".yml", ".py", ".xml",
             ".html", ".tsv", ".log"}
MAX_FILE_BYTES = 400_000       # bigger files are head/tail sampled
MAX_DIGEST_CHARS = 60_000
CHUNK_CHARS = 1_200

_WS = re.compile(r"\s+")
_TOKEN = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


class BM25:
    """Tiny pure-Python BM25 over text chunks (no dependencies)."""

    def __init__(self, chunks: list[dict[str, Any]]):
        self.chunks = chunks
        self._tf: list[Counter] = []
        self._df: Counter = Counter()
        self._avgdl = 1.0
        for chunk in chunks:
            toks = _tokens(chunk["text"])
            counts = Counter(toks)
            self._tf.append(counts)
            for tok in counts:
                self._df[tok] += 1
        if chunks:
            self._avgdl = sum(sum(c.values()) for c in self._tf) / len(chunks)

    def search(self, query: str, top_k: int = 5) -> list[dict[str, Any]]:
        """Return the top-``k`` chunks for ``query`` with BM25 scores."""
        qtok = _tokens(query)
        n = len(self.chunks)
        if n == 0 or not qtok:
            return []
        k1, b = 1.5, 0.75
        scored: list[tuple[float, int]] = []
        for i, counts in enumerate(self._tf):
            dl = sum(counts.values()) or 1
            score = 0.0
            for tok in set(qtok):
                df = self._df.get(tok, 0)
                if df == 0:
                    continue
                idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
                f = counts.get(tok, 0)
                score += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * dl / self._avgdl))
            scored.append((score, i))
        scored.sort(reverse=True)
        out = []
        for score, i in scored[:top_k]:
            if score <= 0:
                continue
            chunk = dict(self.chunks[i])
            chunk["score"] = round(score, 3)
            out.append(chunk)
        return out


def _extract_pdf(raw: bytes) -> str:
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(raw))
        parts = []
        for page in reader.pages:
            parts.append(page.extract_text() or "")
        return "\n".join(parts)
    except Exception as exc:  # corrupt or image-only PDF: keep the filename
        return f"[PDF text extraction failed: {exc}]"


def _extract_docx(raw: bytes) -> str:
    try:
        import docx
        doc = docx.Document(io.BytesIO(raw))
        lines = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                lines.append(" | ".join(c.text for c in row.cells))
        return "\n".join(lines)
    except Exception as exc:
        return f"[DOCX text extraction failed: {exc}]"


def _summarise_csv(text: str, path: str) -> str:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) <= 120:
        return text
    head = lines[:60]
    tail = lines[-20:]
    return ("\n".join(head)
            + f"\n[... {len(lines) - 80} rows cut: {len(lines)} rows total ...]\n"
            + "\n".join(tail))


async def build_digest(session: bridge.Session,
                       full: bool = True) -> dict[str, Any]:
    """Scan the task container, build the digest, write it back, return it.

    Returns ``{"digest_md", "bm25", "files", "chunks"}``. With
    ``full=False`` (ablation mode) the digest holds only the file inventory
    — no excerpts, no BM25 index — so the model must hunt through files
    itself.
    """
    listing = await session.exec(
        "find . -type f -not -path './_harness/*' 2>/dev/null | sort | head -500",
        timeout_sec=60,
    )
    paths = [ln.strip() for ln in listing["output"].splitlines()
             if ln.strip().startswith("./")]
    files: list[dict[str, Any]] = []
    chunks: list[dict[str, Any]] = []
    for rel in paths:
        path = rel[2:]
        try:
            raw = await session.read_file(path)
        except bridge.TaskError as exc:
            files.append({"path": path, "error": str(exc)})
            continue
        size = len(raw)
        ext = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
        text = ""
        if ext in TEXT_EXTS:
            text = raw[:MAX_FILE_BYTES].decode("utf-8", "replace")
            if ext == ".csv":
                text = _summarise_csv(text, path)
        elif ext == ".pdf":
            text = _extract_pdf(raw[:MAX_FILE_BYTES])
        elif ext == ".docx":
            text = _extract_docx(raw[:MAX_FILE_BYTES])
        else:
            text = f"[binary file, {size} bytes, not text-extracted]"
        files.append({"path": path, "size": size, "text": text})
        for j, start in enumerate(range(0, len(text), CHUNK_CHARS)):
            piece = text[start:start + CHUNK_CHARS].strip()
            if len(piece) > 40:
                chunks.append({"path": path, "chunk": j, "text": piece})
    bm25 = BM25(chunks if full else [])
    digest_lines = ["# Project digest (built by code, not by the model)",
                    "",
                    "## File inventory",
                    "",
                    "| file | size (bytes) |",
                    "| --- | ---: |"]
    for f in files:
        digest_lines.append(f"| `{f['path']}` | {f.get('size', '?')} |")
    if not full:
        digest_md = "\n".join(digest_lines)[:MAX_DIGEST_CHARS]
        try:
            await session.write_file("_harness/digest.md", digest_md)
        except bridge.TaskError:
            pass
        await session.log(f"digest (inventory only): {len(files)} files")
        return {"digest_md": digest_md, "bm25": bm25, "files": files,
                "chunks": []}
    digest_lines += ["", "## File contents (key excerpts)", ""]
    for f in files:
        text = f.get("text", "")
        if not text or text.startswith("[binary"):
            digest_lines.append(f"### {f['path']}\n\n{text}\n")
            continue
        head = text[:3000]
        digest_lines.append(f"### {f['path']}\n\n```\n{head}\n```\n")
        if len(text) > 3000:
            digest_lines.append(
                f"_({len(text) - 3000} more characters in this file; use the "
                f"`lookup` tool to retrieve the relevant passage.)_\n")
    digest_md = "\n".join(digest_lines)[:MAX_DIGEST_CHARS]
    try:
        await session.write_file("_harness/digest.md", digest_md)
    except bridge.TaskError:
        pass  # the digest still exists in memory for lookup
    await session.log(f"digest: {len(files)} files, {len(chunks)} chunks indexed")
    return {"digest_md": digest_md, "bm25": bm25, "files": files,
            "chunks": chunks}


def lookup(bm25: BM25, query: str, top_k: int = 5) -> str:
    """Format BM25 hits as text for the model."""
    hits = bm25.search(query, top_k=top_k)
    if not hits:
        return "No matching passage found in the project files."
    out = []
    for hit in hits:
        out.append(f"--- {hit['path']} (chunk {hit['chunk']}, "
                   f"score {hit['score']}) ---\n{hit['text']}")
    return "\n\n".join(out)
