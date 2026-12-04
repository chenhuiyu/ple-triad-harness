# TRIAD — a multi-agent harness for Physical-Engineering's Last Exam

**Competition entry:** Google – Agent Harness on Physical-Engineering's Last
Exam ([Kaggle](https://www.kaggle.com/competitions/physical-engineerings-last-exam)).
TRIAD is an open-source agent harness that solves real engineering tasks —
load calculations, cable sizing, life-cycle costing, foundation strategy,
validation memos — inside the PLE serve protocol.

## The idea in one paragraph

A single prompt cannot do engineering. A licensed engineer does not work
that way either: they read the project folder, make a plan with explicit
acceptance criteria, compute with a calculator (never in their head), write
the deliverable, and then *someone else* checks it. TRIAD copies that
workflow with four phases: a deterministic **digest** turns the project
folder into a structured summary + BM25 index; a **planner** writes
deliverables, hard gates and key numbers with units; a **solver** does the
work with tools, computing only via executed Python; and an independent
**verifier** (fresh context, no write access) re-derives the three most
consequential numbers with its own code and lists every claimed quantity
for a deterministic unit/dimension checker. A budget controller runs the
whole thing in three tiers (scout / standard / deep) and stops early when
the verifier passes twice.

## Layout

```
submission.yaml        # model_api: google-cloud/gemini-3.1-pro-preview
serve.py               # WebSocket server (PLE protocol v1)
harness/
  bridge.py            # protocol client (exec/read_file/write_file/http)
  llm.py               # OpenAI-compatible model client + retries
  digest.py            # deterministic digest + BM25 lookup
  units.py             # deterministic SI dimension checker
  solver.py            # plan -> solve -> verify -> fix pipeline
  budget.py            # scout/standard/deep tiers, wrap-up reserve
  prompts.py
eval/
  mock_tasks/          # 8-task mock dev set (real engineering math,
                       # deterministic graders, kit-style reward)
  mock_evaluator.py    # evaluator side of the protocol (no Docker)
  run_mock.py          # run the harness on the mock dev set + score it
demo/
  run_demo.py          # regenerate figures + dashboard from run results
  dashboard.html       # generated demo dashboard (see below)
figures/               # writeup figures (architecture, score-vs-cost,
                       # failure breakdown)
WRITEUP.md             # Kaggle Writeup draft (~2,000 words)
artifacts/             # mock-dev-set artifacts in kit layout
```

## Quick start (local)

```bash
# 1. Serve a local open-weight model on an OpenAI-compatible endpoint,
#    e.g. llama.cpp server on :8000 with Qwen2.5-3B-Instruct.
# 2. Run the mock dev set:
OPENAI_BASE_URL=http://127.0.0.1:8000/v1 OPENAI_API_KEY=dummy \
MODEL_NAME=qwen2.5-3b-instruct HARNESS_TIER=standard \
python eval/run_mock.py --out runs/standard-qwen3b
# 3. Regenerate the demo dashboard + figures:
python demo/run_demo.py runs/standard-qwen3b
```

## How it runs in the competition

`submission.yaml` declares `model_api: google-cloud/gemini-3.1-pro-preview`.
The evaluator injects that model's URL and key via `OPENAI_BASE_URL` /
`OPENAI_API_KEY` / `MODEL_NAME`; the harness reads them and needs no code
change to switch models. `serve.py` binds `0.0.0.0:$PORT`, accepts one
WebSocket connection per task, and drives it to `done` (or `error`).

## Results (mock dev set, 8 tasks)

See [WRITEUP.md](WRITEUP.md) for the full numbers, the score-vs-cost plot
and the failure breakdown. Headline: the full TRIAD pipeline (standard
tier) beats the single-pass baseline, and the verifier + deterministic unit
check is what converts near-misses (wrong path, wrong unit, unclamped
value) into passes. All numbers are measured on the local mock dev set —
the gated 29-task public dev set needs a Hugging Face token (see
[STATUS.md](../STATUS.md)); the harness runs it unchanged once access
exists.

## License

MIT. See [LICENSE](LICENSE).
```

## Design notes worth knowing

- **Compute with code.** Every number in a deliverable must come out of a
  `calc` run (Python executed in the task container). The calc scripts are
  saved under `_harness/` so the verifier can re-run them.
- **The digest is the highest-leverage step.** Translating the project
  folder into a structured summary + BM25 index before any model call is
  worth more than any prompt tweak: the model stops hunting files and
  starts solving.
- **Verification is independent, not self-checking.** The verifier gets a
  fresh context, no write access, and its own calc scripts; asking the
  solver to check its own work does not move the score.
- **Hard gates dominate the reward.** PLE scores `0.4·partial + 0.6·[all
  hard gates pass]·objective`, so a correct answer at the wrong path is
  worth almost nothing. The plan names the gates; the verifier checks
  them; the harness refuses to finish until they pass.
