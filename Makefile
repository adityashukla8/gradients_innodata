# TaskForge: one-word entry points for judges and reviewers.
ifeq ($(OS),Windows_NT)
VENV_BIN ?= .venv/Scripts
else
VENV_BIN ?= .venv/bin
endif
PY      ?= $(VENV_BIN)/python
HARBOR  ?= $(VENV_BIN)/harbor
DATASET ?= dataset
TASK    ?= $(firstword $(wildcard $(DATASET)/*/))
N       ?= 2
export PYTHONUTF8 = 1

.PHONY: setup test lint validate validate-one adversary solve variation smoke generate docker-build docker-validate docker-smoke

setup:            ## create the virtualenv with TaskForge and Harbor 0.25
	uv venv -q --python 3.12 .venv && uv pip install -q --python $(PY) -e . pytest
	$(HARBOR) --version

test:             ## unit tests for the grader, validation, mutation operators and metrics
	$(PY) -m pytest tests -q

lint:             ## harbor lint every shipped task
	@for t in $(DATASET)/*/; do $(HARBOR) lint $$t && echo "lint ok  $$t"; done

validate:         ## Harbor validation matrix on every shipped task (nop must be 0.0, oracle 1.0); N = parallel trials
	$(PY) -m taskforge.cli harbor $(DATASET) -k 1 -n $(N) --out jobs/matrix

validate-one:     ## the two official commands on one task: make validate-one TASK=dataset/<task>
	$(HARBOR) run -p $(TASK) -a nop    -k 1 -o jobs/nop    --no-delete -y
	$(HARBOR) run -p $(TASK) -a oracle -k 1 -o jobs/oracle --no-delete -y

adversary:        ## 8 cheating strategies per task must all score 0.0
	$(PY) -m taskforge.cli adversary $(DATASET) --out jobs/adversary

variation:        ## pairwise variation across the whole dataset -> evidence/VARIATION.md
	$(PY) -m taskforge.cli variation $(DATASET) --top 8

solve:            ## blind-solve: agents see only instruction.md (needs Claude Code auth)
	$(PY) -m taskforge.cli solve $(DATASET) --models haiku,sonnet,opus --out jobs/solve_eval

smoke:            ## cheapest end-to-end generation: 2 new tasks, no calibration, Harbor-checked (~30-60 min)
	$(PY) -m taskforge.cli run --profile profiles/click.toml --tasks 2 --candidates 6 --workers 1 \
		--no-calibrate --exclude-from $(DATASET) --run-id smoke --harbor

generate:         ## full generation run with calibration (needs Claude Code auth)
	$(PY) -m taskforge.cli run --profile profiles/click.toml --tasks 5 --candidates 14 --workers 3 \
		--exclude-from $(DATASET) --harbor

DOCKER_RUN = docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v "$(CURDIR)":"$(CURDIR)" \
	-w "$(CURDIR)" -e ANTHROPIC_API_KEY -e PY=/opt/venv/bin/python -e HARBOR=/opt/venv/bin/harbor taskforge

docker-build:     ## build the TaskForge runner image (needs only Docker on the host)
	docker build -q -t taskforge .

docker-validate: docker-build  ## `make validate` inside the runner image
	$(DOCKER_RUN) make validate

docker-smoke: docker-build     ## `make smoke` inside the runner image (needs ANTHROPIC_API_KEY)
	$(DOCKER_RUN) make smoke
