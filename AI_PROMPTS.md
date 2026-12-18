# AI usage and prompt log

The brief asked for AI to be used, and for the key prompts to be written down. No paid API key is stored in this repo, and CI does not call a hosted model.

## Tools

| Tool | Role | Paid? |
| --- | --- | --- |
| Gemini | Architecture and the phased plan: Streamlit + Plotly, Kustomize base/overlays, and a kind smoke test | Existing chat. No extra subscription for this repo |
| Optional OpenAI-compatible chat API | Rewrites the on-screen brief only when `INSIGHT_LLM_API_KEY` and `INSIGHT_LLM_BASE_URL` are set | Not used in CI. No key is committed |

The running app has a local analyst (`app/insights.py`) that writes a VOD.L brief and a volatility-surface brief from the startup CSVs. CI prints that brief with `python -m app.insights`. Manifests are checked with `scripts/policy_check.py` and a Kyverno `ValidatingPolicy`. Pushes to `main` build an SBOM with Syft, push the image to GHCR, and sign it with Cosign. SonarQube, Argo CD, Datadog, and Slack are log notes only: each one says which account is missing and what the step would run if that account existed.

## Key prompts

### 1. Challenge

> Please create a github repo, with actions, that contains a docker file, a deployment for k8s (can be a mock — please progress it as much as possible without paying for an actual k8s cluster), a streamlit or dash application that can display a surface or a timeseries (e.g. vod.ln or any pricing timeseries), reading it from csv file on startup. Add placeholders for any tooling you want to implement. Mock any other functionality by printing a message on the action's logs. Use AI as much as possible and include key prompts. Add as many features as possible, but don't spend more than 2 hours.

### 2. Architecture

> Create a 2-hour plan for a GitHub repo with GitHub Actions, a Dockerfile, a K8s deployment progressed as far as possible without paying for a cluster, a Streamlit app displaying a pricing timeseries (e.g. VOD.L) and surface loaded from CSV on startup, plus placeholders for static analysis and enterprise CI/CD tooling.

Outcome: deterministic CSVs, a three-tab Streamlit app, a non-root image, Kustomize `base` / `ci` / `prod`, and a kind cluster in GitHub Actions that curls `/_stcore/health`.

### 3. Data, app, and tests

> Generate a deterministic Python script for VOD.L OHLCV timeseries and a 3D implied volatility surface CSV, a modular Streamlit + Plotly app (`data_loader.py`, `analytics.py`, `main.py`) with startup CSV validation and a Kubernetes diagnostics tab, and a pytest suite.

Notes kept in the implementation:

- `numpy.random.default_rng` with a fixed seed, so the CSVs do not change between machines.
- OHLC rows are repaired after rounding so a 2-decimal high cannot print below the close.
- The loader rejects a missing column, an inverted high, an empty file, a non-positive vol, and a duplicate expiry/moneyness point.
- `make run` and the image both set `PYTHONPATH` so `app` imports cleanly.

### 4. Image and manifests

> Generate a hardened multi-stage Python 3.12 Dockerfile and Kustomize base, ci, and prod overlays with a non-root securityContext, a read-only root filesystem, Downward API env vars, probes on `/_stcore/health`, HPA, PDB, NetworkPolicy, and Ingress.

Notes kept in the implementation:

- No `apt-get` and no `curl` in the runtime image. The Docker `HEALTHCHECK` uses the Python standard library.
- `HOME=/tmp`, Streamlit’s file watcher is off, and the pod mounts an `emptyDir` at `/tmp`.
- Memory limit is 1Gi.
- The CI overlay sets `imagePullPolicy: Never`, one replica, and HPA min=max=1.
- ConfigMap generators set `disableNameSuffixHash: true` so the Deployment’s `envFrom` name stays `market-surface-config`.
- Prod image name is `ghcr.io/ryanwbloom10/market-surface-platform`. The release job only prints the push command.

### 5. Pipeline

> Generate `.github/workflows/ci-cd.yml` running Ruff, Bandit, Pytest, Hadolint, Kubeconform, Trivy, an ephemeral kind deploy of `k8s/overlays/ci`, and a curl of `/_stcore/health`.

Notes kept in the implementation:

- `kubectl` is installed before `kubeconform`.
- The kind cluster name is `market-surface-ci` on both create and `kind load`.
- The smoke test retries port-forward and dumps pod status on failure.
- Trivy reports HIGH and CRITICAL findings and does not fail the job (`exit-code: 0`).
- Kyverno, Syft, the GHCR push, and Cosign run for real. SonarQube, Argo CD, Datadog, and Slack are notes that describe the missing account and the call that would be made.

## How to turn on a hosted model later

```bash
export INSIGHT_LLM_BASE_URL="https://api.example.com/v1"
export INSIGHT_LLM_API_KEY="..."
export INSIGHT_LLM_MODEL="your-model"
python -m app.insights
```

The local brief is computed first. The hosted model is only asked to rewrite it, and the numeric observations from the CSV stay attached. If the call errors, the UI keeps the local brief and records the failure.
