# GitHub setup for TRIAD

## One-time setup (needs the user — no GitHub auth exists in this environment)

```bash
# 1. Create the repository on GitHub (web UI or `gh auth login` first):
#    https://github.com/new — name it `ple-triad-harness`, public.
#    (Keep it public at competition close; a private repo during the
#    competition needs the ple-submission GitHub App installed.)

# 2. From the repo directory, point at the new remote and push:
cd ~/workspace/google-agent-harness/repo
git init -b main
git add -A
git commit -m "TRIAD harness for PLE: plan-solve-verify pipeline + mock dev set"
git remote add origin https://github.com/chenhuiyu/ple-triad-harness.git
git push -u origin main

# 3. Record the 40-character commit SHA for the Kaggle Writeup:
git rev-parse HEAD
```

## Before submitting to Kaggle

- [ ] `submission.yaml` has the target model:
      `model_api: google-cloud/gemini-3.1-pro-preview`
- [ ] `artifacts/` is the real 29-task dev-set export from
      `uv run python eval/run.py` (needs HF access to the gated dataset;
      see STATUS.md — the current `artifacts/` is the 8-task mock export).
- [ ] `uv run python -m kit check` reports `ready to submit`
      (needs a human-approved run of the official kit — it cannot be run
      from this sandbox).
- [ ] Repo is public; LICENSE (MIT) at the root.
- [ ] Kaggle Writeup: New Writeup → Project Links → repo URL + commit SHA
      at the top → Submit before 2027-01-05 23:59 UTC.

## Updating after a new run

```bash
cd ~/workspace/google-agent-harness/repo
git add -A
git commit -m "Regenerate artifacts: <what changed>"
git push
git rev-parse HEAD   # paste the new SHA into the Kaggle Writeup
```

Note: every committed version of `artifacts/` stays in git history and
counts toward the 1 GiB repo limit — squash old artifact commits if the
repo grows past ~512 MiB.
