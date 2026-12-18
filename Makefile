.PHONY: data run lint test agent docker-build docker-run k8s-validate

PYTHON ?= python3
export PYTHONPATH := .

data:
	$(PYTHON) scripts/generate_data.py

run:
	$(PYTHON) -m streamlit run app/main.py

lint:
	ruff check app/ scripts/ tests/
	ruff format --check app/ scripts/ tests/
	bandit -r app/ scripts/ -ll

test:
	pytest

agent:
	$(PYTHON) -m app.insights

docker-build:
	docker build -t market-surface-platform:local .

docker-run:
	docker run --rm --read-only --tmpfs /tmp:size=64m -p 8501:8501 market-surface-platform:local

k8s-validate:
	kubectl kustomize k8s/overlays/ci >/dev/null
	kubectl kustomize k8s/overlays/prod >/dev/null
	kubectl kustomize k8s/overlays/ci | $(PYTHON) scripts/policy_check.py
	kubectl kustomize k8s/overlays/prod | $(PYTHON) scripts/policy_check.py
	@echo "Kustomize overlays rendered and passed the policy check."
