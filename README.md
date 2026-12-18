# Market Surface Platform

![CI/CD Pipeline](https://github.com/RyanwBloom10/market-surface-platform/actions/workflows/ci-cd.yml/badge.svg)

A containerized market viewer. On startup it reads two CSV files and draws a **VOD.L** price history and a **3D implied volatility surface**. The same repo builds a non-root image, renders Kustomize manifests for a throwaway `kind` cluster and a prod-shaped overlay, and runs that path in GitHub Actions.

The prices are synthetic and deterministic. They are not a live Vodafone quote.

AI usage, including the prompts, is in [AI_PROMPTS.md](AI_PROMPTS.md).

## What the app shows

- **VOD.L timeseries.** Candles or a close line, date filter, SMA and EMA, Bollinger Bands, volume, 20-day realized vol, and an underwater drawdown curve. KPI cards show last price, period return, annualized vol, max drawdown, and average volume.
- **Volatility surface.** Plotly 3D surface of moneyness × expiry × implied vol, plus a 2D smile with selectable expiries.
- **Local insight agent.** `app/insights.py` writes a short brief from those same frames. It is on the two chart tabs and it prints in CI. A hosted model is used only if `INSIGHT_LLM_API_KEY` and `INSIGHT_LLM_BASE_URL` are set. They are not set in this repo or in Actions.
- **Runtime tab.** CSV load time, row counts, schema sources, and pod name / namespace / node. In Kubernetes those three come from the Downward API.

## Pipeline

```mermaid
flowchart LR
    A[Push or PR] --> B[Job 1: Ruff, Bandit, Pytest<br/>Local insight agent]
    A --> C[Job 2: Hadolint, kubeconform<br/>policy check, Kyverno, Trivy]
    B --> D[Job 3: kind cluster<br/>load image, apply overlays/ci<br/>curl /_stcore/health]
    C --> D
    D --> E[Job 4 on main only<br/>Syft SBOM, GHCR push, Cosign sign]
```

| Stage | What runs |
| --- | --- |
| Code | ruff, bandit, pytest, `python -m app.insights` |
| Image and YAML | hadolint, kubeconform, `scripts/policy_check.py`, Kyverno, trivy, image build |
| Cluster | ephemeral kind, rollout, HTTP health check |
| Release, main only | Syft SBOM artifact, push to GHCR, Cosign keyless signature and verify |

Job 4 runs on pushes to `main` only. Pull requests stop after the kind smoke test.

SonarQube, Argo CD, Datadog, and Slack need accounts this repo does not have. Each one is a log note in Actions describing the command that would run if the token or server existed. Those notes do not claim the call succeeded.

Pull requests also run two comment agents. The review agent posts one note on the diff when `INSIGHT_LLM_API_KEY` and `INSIGHT_LLM_BASE_URL` are set, and only looks for a root container, a probe that left `/_stcore/health`, a dropped CSV column, or a removed test. Without those secrets it prints that list and does not comment. If either startup CSV changes, the local analyst posts the VOD.L brief and the volatility brief. A failed CI run gets one failure note on the open pull request. These comments do not decide whether the build passes.

## Layout

```text
app/                 Streamlit UI, CSV loader, analytics, insight agent
data/                vod_l_timeseries.csv, vol_surface.csv
scripts/             CSV generator and manifest policy check
k8s/base             Deployment, Service, ConfigMap, HPA, PDB, NetworkPolicy
k8s/overlays/ci      1 replica, imagePullPolicy Never, tag :ci
k8s/overlays/prod    3 replicas, Ingress, ghcr.io image name
.github/workflows/   ci-cd.yml
```

## Local quickstart

Python 3.12 is what CI and the image use.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

make data    # CSVs are already committed; this regenerates them
make lint
make test
make agent   # prints the local insight brief
make run     # http://localhost:8501
```

Docker:

```bash
make docker-build
make docker-run
```

Manifests, if you have `kubectl`:

```bash
make k8s-validate
kubectl kustomize k8s/overlays/ci
kubectl kustomize k8s/overlays/prod
```

`k8s/overlays/prod` is the promotion shape. CI does not apply it, because there is no long-running cluster. The Ingress host `market-surface.example.com` is an example. Pushes to `main` publish `ghcr.io/ryanwbloom10/market-surface-platform:<git sha>` and sign that digest.

## Kubernetes choices that matter for the smoke test

- Container user `10001`, read-only root filesystem, all capabilities dropped, service-account token not mounted.
- Probes use Streamlit’s `/_stcore/health`.
- Writable files go to an `emptyDir` on `/tmp`. `HOME` is `/tmp`.
- CI loads `market-surface-platform:ci` into kind and sets `imagePullPolicy: Never`.
- The CI HPA is pinned to one replica so it cannot scale onto a node that does not have the image.

## Screenshots

![VOD.L timeseries](docs/timeseries.png)

![Implied volatility surface](docs/vol-surface.png)
