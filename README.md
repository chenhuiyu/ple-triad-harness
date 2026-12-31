# TRIAD — a multi-agent harness for Physical-Engineering's Last Exam

[![License](https://img.shields.io/github/license/chenhuiyu/ple-triad-harness)](LICENSE) [![Last commit](https://img.shields.io/github/last-commit/chenhuiyu/ple-triad-harness)](https://github.com/chenhuiyu/ple-triad-harness/commits) [![Stars](https://img.shields.io/github/stars/chenhuiyu/ple-triad-harness?style=flat)](https://github.com/chenhuiyu/ple-triad-harness/stargazers)

**Competition entry:** Google – Agent Harness on Physical-Engineering's Last
Exam ([Kaggle](https://www.kaggle.com/competitions/physical-engineerings-last-exam)).
TRIAD turns a project folder into a plan, executes calculations in Python and prepares engineering deliverables for the PLE serve protocol.

**A review exercise.** Suppose a mock brief specifies 4 kW for 3 hours. The expected energy is 12 kWh. Follow the units from the input through the plan and executed arithmetic to the final memo. A result of “12 kW” gets the digits right and the quantity wrong. This illustrative check is separate from the scored mock tasks.

[Local run](#quick-start-local) · [Mock evaluation](#results-mock-dev-set-8-tasks) · [Design notes](#design-notes-worth-knowing)

The local evaluation has eight mock tasks. It exercises the harness and gives a trace to inspect. It does not measure performance on the hidden competition set.

![TRIAD   /   Following a number from source to report](docs/workflow-overview.svg)

## Follow one calculation

A deterministic **digest** turns the project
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
and the failure breakdown. What is measured so far: the harness mechanics
work end to end — the stub-model run scores 1.000 on the wind task (13
protocol requests, 6.5 s). On real 3B-class local models the wind task
scores 0.000 in every pilot so far, in two distinct ways: Qwen2.5-3B
loops on broken calc code, Phi-3-mini answers in text and never writes
the deliverable. Those failures drove three harness fixes (repeat-call
detection, a deliverable-named nudge, no early return on text-only
replies) that measurably changed behaviour. The full ablation matrix
(scout / standard / deep × Qwen2.5-3B / Phi-3-mini, plus an
inventory-digest ablation) is running; its numbers fill the Writeup's
tables. All numbers are measured on the local mock dev set — the gated
29-task public dev set needs a Hugging Face token (see
[STATUS.md](../STATUS.md)); the harness runs it unchanged once access
exists.

## License

MIT. See [LICENSE](LICENSE).
```

## Design notes worth knowing

- **Compute with code.** Every number in a deliverable must come out of a
  `calc` run (Python executed in the task container). The calc scripts are
  saved under `_harness/` so the verifier can re-run them.
- **The digest is designed to be the highest-leverage step.** Translating
  the project folder into a structured summary + BM25 index before any
  model call is meant to stop the model hunting files and start it
  solving; the inventory-digest ablation in the matrix measures exactly
  how much it is worth.
- **Verification is independent, not self-checking.** The verifier gets a
  fresh context, no write access, and its own calc scripts. A solver
  re-reading its own work re-reads its own reasoning; the verifier must
  redo the arithmetic and compare.
- **Hard gates dominate the reward.** PLE scores `0.4·partial + 0.6·[all
  hard gates pass]·objective`, so a correct answer at the wrong path is
  worth almost nothing. The plan names the gates; the verifier checks
  them before anything else.

---

[Project map · 项目地图](https://github.com/chenhuiyu/chenhuiyu.github.io#项目地图--project-map) · [Research briefs](https://github.com/chenhuiyu/crewline) · [Build an agent](https://github.com/chenhuiyu/agent-engineering-from-scratch)
