# Tooling placeholders

The challenge allows tooling that is not connected yet, as long as the Actions log says so. This repo does that in the **Tooling placeholders** job in [`.github/workflows/ci-cd.yml`](.github/workflows/ci-cd.yml).

A note means the call was not made. It does not mean the call succeeded.

## Where to read the notes

1. Open [Actions](https://github.com/RyanwBloom10/market-surface-platform/actions).
2. Open a **CI/CD — Market Surface Platform** run, from a pull request or from `main`.
3. Open the **Tooling placeholders** job.

That job runs on every pull request and every push. Job 4, the release job, runs only on `main`. Its last step points back to **Tooling placeholders**.

Job 1 also prints the SonarQube note, next to the Ruff and Bandit steps that actually run.

## What actually runs

These are real checks. A failure in the required jobs blocks a merge to `main`.

| Tool | Where | What it does |
| --- | --- | --- |
| Ruff | Job 1 | Lint and format check |
| Bandit | Job 1 | Python security lint |
| pytest | Job 1 | Unit tests |
| Local insight agent | Job 1 | Prints the VOD.L brief and the volatility brief from the CSVs |
| Hadolint | Job 2 | Lints the Dockerfile |
| kubeconform | Job 2 | Validates the rendered `ci` and `prod` manifests |
| `scripts/policy_check.py` | Job 2 | Fails if a Deployment misses the security baseline |
| Kyverno | Job 2 | Applies `k8s/policies/baseline.yaml` to both overlays |
| Trivy | Job 2 | Reports HIGH and CRITICAL image findings. It does not fail the job |
| kind | Job 3 | Deploys `k8s/overlays/ci` and checks `/_stcore/health` |
| Syft | Job 4, `main` only | Writes an SBOM artifact |
| GHCR | Job 4, `main` only | Pushes `ghcr.io/ryanwbloom10/market-surface-platform:<git sha>` |
| Cosign | Job 4, `main` only | Signs that digest and verifies the signature |

## What is only a note

Each step below prints the missing account and the command that would run if that account existed.

| Placeholder | Missing | What the step would do |
| --- | --- | --- |
| SonarQube | `SONAR_TOKEN` and a project key | Run `sonar-scanner` on `app/`, `scripts/`, and `tests/`, upload coverage, and fail on a red quality gate |
| Coverage upload | `CODECOV_TOKEN` | Run `pytest --cov=app --cov-report=xml` and upload `coverage.xml`. pytest itself already fails the build on a failed test |
| Live market data | A vendor API key | Download the latest VOD.L bars and refresh `data/vod_l_timeseries.csv`. The committed files are synthetic |
| Prometheus | A Prometheus server | Scrape the app after the rollout and fail if the target is down. The smoke test today only checks `/_stcore/health` |
| Grafana | A Grafana server | Open a dashboard of request rate, latency, and `/_stcore/health`. The app does not expose Prometheus metrics yet, so this would sit on the Prometheus scrape |
| Argo CD | An Argo CD server and a long-running cluster | Set the `prod` image to the git SHA, sync `market-surface-prod`, and wait until the application is Synced and Healthy |
| Datadog | `DATADOG_API_KEY` | `POST /api/v1/events` with the deploy title, tags, and image name |
| Slack | `SLACK_WEBHOOK_URL` | Post a release message to `#platform-releases` |
| PagerDuty | `PAGERDUTY_ROUTING_KEY` | Send a resolve event after a green smoke test, and a trigger event if that check failed. A failed health check already fails job 3 |

## How to tell a note from a real step

Open the step log.

- A real step runs the tool. Examples: `ruff check`, `pytest`, `kyverno apply`, `curl` of `/_stcore/health`, `docker push`, `cosign verify`.
- A placeholder step only prints lines such as `did not run`, `was not sent`, or `is not configured`, then describes the command that would run.

The **Tooling placeholders** job does not decide whether a pull request can merge. The required checks are the three jobs named in the branch rule: lint and tests, container and manifest validation, and the kind smoke test.
