.PHONY: install playground run test test-integration data train eval-routing

install:
	uv sync

playground:
	uv run adk web app --host 127.0.0.1 --port 18081 --reload_agents

run:
	uv run uvicorn app.agent_runtime_app:agent_runtime --host 127.0.0.1 --port 8080 --reload

test:
	uv run pytest tests/unit -v

test-integration:
	uv run pytest tests/integration -v

data:
	uv run --group ml python scripts/build_datasets.py

train:
	uv run --group ml python scripts/train_injection.py

eval-routing:
	uv run --group ml python scripts/eval_routing.py
