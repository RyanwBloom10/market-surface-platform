# How to view and run this

This is the short path for someone reviewing the repo. There is no public website. The app runs on your machine, and the Kubernetes cluster in GitHub Actions exists only for that job.

## 1. Look first, install nothing

Open the [README](README.md). It shows the VOD.L chart and the 3D volatility surface.

The green badge on that page is the pipeline: [Actions](https://github.com/RyanwBloom10/market-surface-platform/actions). A passing run means the tests, the image build, and a real deploy onto a temporary `kind` cluster all succeeded.

## 2. Run the app

You need Python 3.12.

```bash
git clone https://github.com/RyanwBloom10/market-surface-platform.git
cd market-surface-platform
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
make run
```

If `make` is not installed, run `streamlit run app/main.py` from the repo root instead. That command does not need `PYTHONPATH`.

Open http://localhost:8501. Leave that terminal running. Stop it with Ctrl+C.

What you should see:

| Tab | What it is |
| --- | --- |
| VOD.L Timeseries | Candles or a close line, date filter, moving averages, Bollinger Bands, volume, rolling volatility, drawdown, and five summary numbers |
| 3D Volatility Surface | Implied vol by moneyness and expiry, plus a 2D smile for the expiries you pick |
| Runtime & Health | How long the CSVs took to load, row counts, and the host or pod name |

The prices are synthetic. They are generated once by `scripts/generate_data.py` and committed under `data/`. The app does not call a market-data vendor.

On startup, `app/data_loader.py` reads both CSVs, checks the column names and types, and refuses a file that is empty, missing a column, has a blank number, or has a high below the close. The charts then call `app/analytics.py`. The text box on the chart tabs is `app/insights.py`, which describes the window from those same numbers. The SMA and EMA sentences use the same windows as the sliders.

You do not need an API key to run this. A hosted model is used only when both `INSIGHT_LLM_API_KEY` and `INSIGHT_LLM_BASE_URL` are set in the environment. Those values are read from GitHub Actions secrets if configured. They are not in the git history.

## 3. Run the checks the pipeline runs

From the same virtualenv:

```bash
make lint    # ruff and bandit
make test    # pytest
make agent   # print the VOD.L brief and the volatility brief
make k8s-validate
```

`make k8s-validate` needs `kubectl`. It renders `k8s/overlays/ci` and `k8s/overlays/prod`, then checks that the Deployment is non-root, read-only, probed on `/_stcore/health`, and given CPU and memory limits.

Docker is optional. If Docker is running:

```bash
make docker-build
make docker-run
```

That is the same site on port 8501, as user `10001`, with a read-only root filesystem and a 64 MB tmpfs on `/tmp`. You do not need a Kubernetes cluster for this step.

## 4. How a change gets to main

`main` does not accept a direct push once branch protection is on. Open a pull request. GitHub will merge it only after these three checks are green, and only if the branch is up to date with `main`:

1. **Lint, SAST & Unit Tests** — Ruff, Bandit, pytest, and the local insight brief.
2. **Container & K8s Manifest Validation** — Hadolint, kubeconform, `scripts/policy_check.py`, Kyverno, Trivy, and an image build.
3. **Ephemeral Kubernetes Deploy & Smoke Test** — build the image, start a `kind` cluster, load the image, apply `k8s/overlays/ci`, wait for the rollout, and request `/_stcore/health`.

A second person does not have to approve. After those three are green, the pull request can be merged.

A merge to `main` then runs job 4. That job writes a Syft SBOM, pushes `ghcr.io/ryanwbloom10/market-surface-platform:<git sha>`, and signs that digest with Cosign. On any `main` Actions run, `sbom.spdx.json` is under Artifacts in the `sbom` download. `k8s/overlays/prod` is the shape that would be used on a long-running cluster. Nothing in this repo applies it. `market-surface.example.com` and the TLS secret name `market-surface-tls` are examples, and the overlay image tag `1.0.0` is the promotion name.

## 5. What the other workflows do

These do not decide whether a pull request can merge.

| Workflow | When | What you see |
| --- | --- | --- |
| PR review | Every pull request | One upserted comment. It looks for a root container, a probe that left `/_stcore/health`, a dropped CSV column, or a removed test. It does not comment on style. If the model secrets are set and the model answers, that review is the comment. If the secrets are unset, the call is rate-limited, or the call fails, a local check of the same diff is the comment. |
| Data brief | A pull request changes `data/vod_l_timeseries.csv` or `data/vol_surface.csv` | The same VOD.L and volatility brief the app shows, posted on the pull request. This uses the local analyst and does not need a model key. |
| Failure note | The CI workflow fails | One comment on the open pull request. It reads the failed log and names the likely cause. It does not re-run the check. |

## 6. What is only a note

Open the **Tooling placeholders** job on any Actions run. It prints one note per tool that has no account:

- SonarQube
- coverage upload
- a live market-data feed
- Prometheus
- Grafana
- Argo CD
- Datadog
- Slack
- PagerDuty

Each note says the call was not made, and what the step would run if the account existed. Those lines do not mean the call succeeded. The same list, plus the tools that do run, is in [PLACEHOLDERS.md](PLACEHOLDERS.md).

The local analyst, the unit tests, the image build, the Kyverno policy, and the `kind` health check are the parts that actually run.
