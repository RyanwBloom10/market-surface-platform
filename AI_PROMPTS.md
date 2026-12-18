# AI usage and prompt log

The brief asked for AI to be used, and for the key prompts to be written down. CI runs with no paid API key. No key is stored in this repo.

## Tools and subscriptions

| Tool | Role | Paid? |
| --- | --- | --- |
| Gemini | Architecture plan and the file tree | Existing chat. No extra subscription for this repo |
| Cursor | Coding assistant that applied the prompts below | Included with the editor. No API key is committed |
| OpenAI-compatible chat API | Optional rewrite of the local brief when `INSIGHT_LLM_API_KEY` and `INSIGHT_LLM_BASE_URL` are set | Not required to run CI. No key is committed |

## Part A: Core build prompts

### 1. Architecture

> Plan a GitHub repo for a containerized market viewer built with Streamlit and Plotly. On startup, read two committed CSVs: a VOD.L OHLCV timeseries and an implied volatility surface. Do not call a live market-data API. Progress the Kubernetes deployment as far as possible without paying for a cluster by using Kustomize (base, overlays/ci, overlays/prod) and testing it inside GitHub Actions on an ephemeral kind cluster. Break the build into app, container, manifests, and CI, and propose the file tree.

### 2. Deterministic data, validation, and tests

> Write a deterministic Python generator (`numpy.random.default_rng` with a fixed seed) for ~520 business days of synthetic VOD.L OHLCV bars and an 8×15 implied volatility surface grid. Write a startup CSV loader with strict schema and domain validation (missing columns, empty files, non-positive vol, inverted OHLC bounds, duplicate expiry/moneyness points) plus pytest unit tests.

### 3. Modular Streamlit application

> Build a three-tab Streamlit + Plotly app that loads and validates both CSVs once on startup. Tab 1: candlestick/line toggle, date filter, SMA/EMA sliders, Bollinger Bands, volume, 20-day rolling volatility, underwater drawdown, and 5 KPI cards. Tab 2: 3D implied volatility surface and multi-tenor 2D smile slice. Tab 3: CSV load latency, row counts, and Kubernetes Downward API metadata (`POD_NAME`, `POD_NAMESPACE`, `NODE_NAME`).

### 4. Local insight agent with optional LLM enrichment

> Add a deterministic local market analyst (`app/insights.py`) that summarizes the active VOD.L window (respecting the chart's SMA/EMA sliders) and the volatility surface, and can also run from CLI in CI. If `INSIGHT_LLM_API_KEY` and `INSIGHT_LLM_BASE_URL` are set, optionally call an OpenAI-compatible `/chat/completions` endpoint to rewrite the brief while preserving numeric observations; if unset or failing, fall back cleanly to the local brief without committing any secrets.

### 5. Hardened multi-stage container and Kubernetes manifests

> Write a multi-stage `python:3.12-slim` Dockerfile running as UID 10001 with `HOME=/tmp`, Streamlit file watcher disabled, no apt/curl, and a Python stdlib `HEALTHCHECK` against `http://127.0.0.1:8501/_stcore/health`. Pair it with Kustomize base, `overlays/ci`, and `overlays/prod` manifests enforcing non-root execution, `readOnlyRootFilesystem: true` with an `/tmp` emptyDir, `capabilities.drop: [ALL]`, `automountServiceAccountToken: false`, resource requests/limits, startup/readiness/liveness probes, HPA, PDB, NetworkPolicy, and a matching Kyverno ValidatingPolicy plus a local Python policy check.

### 6. DevSecOps CI/CD pipeline and honest tooling placeholders

> Write `.github/workflows/ci-cd.yml` with pinned action/CLI versions. On every PR and push, run Ruff, Bandit, pytest, `python -m app.insights`, Hadolint, kubeconform `-strict`, `scripts/policy_check.py`, Kyverno, Docker build, and Trivy (`HIGH,CRITICAL`, non-blocking), followed by an ephemeral kind cluster deploy of `k8s/overlays/ci` and a live curl check against `/_stcore/health`. On pushes to `main` only, generate a Syft SBOM, push to GHCR, and keyless-sign/verify the digest with Cosign. Put unconnected enterprise tools (SonarQube, Codecov, live market data, Prometheus, Grafana, Argo CD, Datadog, Slack, PagerDuty) into a dedicated Tooling placeholders job that logs what is missing and what would run—never faking a success.

### 7. Non-blocking AI PR and failure agents

> Add two non-gating workflows: `pr-agents.yml` and `failure-explainer.yml`. Include (1) a narrowly scoped PR diff reviewer that checks only for root containers, probes leaving `/_stcore/health`, removed required CSV columns, or deleted tests (skipping style), (2) a CSV-change detector that posts the local market brief on PRs touching `data/*.csv`, and (3) a `workflow_run` failure explainer that summarizes failed CI logs on the open PR. Use hidden HTML comment markers to upsert a single comment per agent instead of stacking comments, and unit-test all scripts with mocked HTTP responses.

## Part B: Debugging, verification, and hardening prompts

### 8. Fixing real kind and GHCR CI failures

> Fix three issues hit during CI verification: (1) pin the CI overlay HPA to `minReplicas: 1` / `maxReplicas: 1` so it cannot scale onto a node lacking the local kind image, (2) add `disableNameSuffixHash: true` to `configMapGenerator` so `envFrom` stays bound to `market-surface-config`, and (3) disable Buildx default provenance attestations (`--provenance=false` / `BUILDX_NO_DEFAULT_ATTESTATIONS=1`) so GHCR accepts the manifest push before Cosign signs the digest.

### 9. Edge-case and resilience hardening

> Audit the repo for subtle failure modes and patch them: repair rounded OHLC highs/lows in `generate_data.py`, reject NaN/blank numeric CSV cells in `data_loader.py`, make direct `streamlit run app/main.py` work without exporting `PYTHONPATH`, add bounded retry/backoff on HTTP 429 in `scripts/llm_client.py` so a rate-limited call falls back to the local diff check instead of posting a raw error, and update `make docker-run` to enforce `--read-only --tmpfs /tmp:size=64m`.

### 10. Doc-to-code consistency audit

> Audit `README.md`, `HOWTO.md`, `PLACEHOLDERS.md`, and `AI_PROMPTS.md` against `Makefile` and `.github/workflows/ci-cd.yml`. Ensure every documented command, security flag, real check, and placeholder log note matches actual repo behavior with zero stale claims.

## How to turn on a hosted model later

```bash
export INSIGHT_LLM_BASE_URL="https://api.openai.com/v1"
export INSIGHT_LLM_API_KEY="..."
export INSIGHT_LLM_MODEL="gpt-4o-mini"
python -m app.insights
```

The local brief is computed first. The hosted model is only asked to rewrite it, and the numeric observations from the CSV stay attached. If the call errors, the local brief is what remains. `https://api.openai.com/v1` is the value when the key is an OpenAI key. The client posts to `{BASE_URL}/chat/completions`.
