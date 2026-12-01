# TaskForge: one-word entry points for judges and reviewers.
PY      ?= .venv/bin/python
HARBOR  ?= .venv/bin/harbor
DATASET ?= dataset
TASK    ?= $(firstword $(wildcard $(DATASET)/*/))

.PHONY: setup lint validate validate-one adversary solve generate report docker-validate

setup:            ## create the virtualenv with TaskForge and Harbor 0.25
	uv venv -q --python 3.12 .venv && uv pip install -q --python $(PY) -e .
	$(HARBOR) --version

lint:             ## harbor lint every shipped task
	@for t in $(DATASET)/*/; do $(HARBOR) lint $$t && echo "lint ok  $$t"; done

validate:         ## Harbor validation matrix on every shipped task (nop must be 0.0, oracle 1.0)
	$(PY) -m taskforge.cli harbor $(DATASET) -k 1 -n 4 --out jobs/matrix

validate-one:     ## the two official commands on one task: make validate-one TASK=dataset/<task>
	$(HARBOR) run -p $(TASK) -a nop    -k 1 -o jobs/nop    --no-delete -y
	$(HARBOR) run -p $(TASK) -a oracle -k 1 -o jobs/oracle --no-delete -y

adversary:        ## 8 cheating strategies per task must all score 0.0
	$(PY) -m taskforge.cli adversary $(DATASET) --out jobs/adversary

solve:            ## blind-solve: agents see only instruction.md (needs claude CLI auth)
	$(PY) -m taskforge.cli solve $(DATASET) --models haiku,sonnet,opus --out jobs/solve_eval

generate:         ## generate a fresh dataset end to end (needs claude CLI auth)
	$(PY) -m taskforge.cli run --profile profiles/click.toml --tasks 5 --candidates 14 --workers 3 --harbor

docker-validate:  ## run `make validate` inside the TaskForge image (needs only Docker on the host)
	docker build -q -t taskforge .
	docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v "$(CURDIR)":"$(CURDIR)" -w "$(CURDIR)" \
		-e PY=/opt/venv/bin/python -e HARBOR=/opt/venv/bin/harbor taskforge make validate
