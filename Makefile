UV ?= uv
HARNESS := targets/validation-harness
LLAMA_ROUTER_TIER ?= med
SET ?= demo
TIER ?= med
REFERENCE_DATE ?= 2026-06-20
RESUME ?=
TRACE_FILE ?= $(CURDIR)/artifacts/hub-trace/trace.jsonl
CORPUS_PROVENANCE ?= $(wildcard $(CURDIR)/artifacts/clinical-sandbox/corpus-provenance.json)
CIEL_VERSION ?= v2026-04-28
UV_PROJECT_ENVIRONMENT ?= $(CURDIR)/$(HARNESS)/.venv
export UV_PROJECT_ENVIRONMENT

SANDBOX_MAKE_ENV = \
	$(if $(PROFILES),SANDBOX_PROFILES="$(PROFILES)") \
	$(if $(ALL),SANDBOX_ALL="$(ALL)") \
	$(if $(WITH_LLAMA),WITH_LLAMA="$(WITH_LLAMA)") \
	$(if $(WITH_MEDLOG),WITH_MEDLOG="$(WITH_MEDLOG)")

.PHONY: review review-replies review-hooks-install \
	up down reset status logs \
	sandbox-up sandbox-down sandbox-status sandbox-reset \
	sandbox-smoke sandbox-workflows-smoke sandbox-profiles-smoke sandbox-project-smoke \
	sandbox-baseline-bake sandbox-baseline-export sandbox-baseline-publish \
	medlog-up medlog-down medlog-status medlog-smoke \
	llama-router-up llama-router-down llama-router-models llama-router-small-model-proof \
	med-agent-hub-build med-agent-hub-up med-agent-hub-logs med-agent-hub-restart med-agent-hub-test \
	chartsearch-build querystore-build openmrs-source-pair-build openmrs-source-pair-test \
	repository-lines-check repository-lines-pr-check deployed-sources-check chartsearch-smoke \
	chartsearch-esm-build chartsearch-esm-dev \
	chartsearch-test querystore-test querystore-test-integration \
	chartsearch-configure querystore-configure querystore-reindex querystore-recreate-index \
	chartsearch-backend chartsearch-doctor \
	catalyst-mvp-up catalyst-mvp-external catalyst-mvp-seed catalyst-mvp-warm catalyst-mvp-health \
	catalyst-smoke catalyst-mvp-restart catalyst-mvp-down catalyst-mvp-reset \
	catalyst-superset-status catalyst-superset-import catalyst-mvp-ui-update catalyst-mvp-source-update \
	validate-preflight validate-dashboard validate-run run-eval \
	load-test orphan-fk-check import-smoke completeness-check ciel-fetch test

# --- Integrated Clinical Sandbox (default local environment) ---
# Starts OpenMRS 3 + QueryStore, stock OpenELIS 2, Central HAPI FHIR v8 SHR,
# shared Med Agent Hub, host llama-router (:8077), and MedLog (:15000 / :18080).
# Options: PROFILES=ips,analytics  ALL=1  WITH_LLAMA=0  WITH_MEDLOG=0  ARGS="..."
up: sandbox-up
down: sandbox-down
reset: sandbox-reset
status: sandbox-status

sandbox-up:
	$(SANDBOX_MAKE_ENV) ./scripts/clinical-sandbox.sh up $(ARGS)

sandbox-down:
	$(SANDBOX_MAKE_ENV) ./scripts/clinical-sandbox.sh down $(ARGS)

sandbox-status:
	$(SANDBOX_MAKE_ENV) ./scripts/clinical-sandbox.sh status $(ARGS)

sandbox-reset:
	$(SANDBOX_MAKE_ENV) ./scripts/clinical-sandbox.sh reset $(ARGS)

logs:
	@env_arg=""; [ -f artifacts/clinical-sandbox/sandbox.env ] && env_arg="--env-file artifacts/clinical-sandbox/sandbox.env"; \
	docker compose $$env_arg -f compose/clinical-sandbox.yml logs -f --tail=200

sandbox-smoke:
	./scripts/clinical-sandbox.sh smoke

sandbox-workflows-smoke:
	./scripts/clinical-sandbox.sh workflows-smoke

sandbox-profiles-smoke:
	$(SANDBOX_MAKE_ENV) ./scripts/clinical-sandbox.sh profiles-smoke $(ARGS)

sandbox-project-smoke:
	./scripts/clinical-sandbox.sh project-smoke

sandbox-baseline-bake:
	./scripts/clinical-sandbox.sh bake

sandbox-baseline-export:
	./scripts/clinical-sandbox.sh baseline-export

sandbox-baseline-publish:
	NAME=$(NAME) ./scripts/clinical-sandbox.sh baseline-publish

# --- Standalone MedLog & host llama-router controls (also managed by sandbox-up/down) ---
medlog-up:
	./scripts/medlog-stack.sh up

medlog-down:
	./scripts/medlog-stack.sh down

medlog-status:
	./scripts/medlog-stack.sh status

medlog-smoke:
	./scripts/medlog-stack.sh smoke

llama-router-up:
	@case "$(LLAMA_ROUTER_TIER)" in \
	  low|med) MAX=0;; \
	  high) MAX=1;; \
	  *) echo "LLAMA_ROUTER_TIER must be low|med|high (got: $(LLAMA_ROUTER_TIER))"; exit 1;; \
	esac; \
	command -v llama-server >/dev/null 2>&1 || { \
	  echo "ERROR: 'llama-server' not on PATH — install llama.cpp (build 9430+) first."; exit 1; }; \
	echo "==> llama-router daemon on :$${LLAMA_ROUTER_PORT:-8077} (tier=$(LLAMA_ROUTER_TIER), models-max=$$MAX)"; \
	LLAMA_ROUTER_MODELS_MAX=$$MAX ./scripts/llama-router-up.sh --daemon

llama-router-down:
	@./scripts/llama-router-down.sh

llama-router-models:
	@curl -fsS -m 5 "http://127.0.0.1:$${LLAMA_ROUTER_PORT:-8077}/v1/models" \
	  | python3 -c "import sys,json; d=json.load(sys.stdin); ms=d.get('data',[]); print('models on :8077:' if ms else 'no models loaded'); [print(f'  - {m[\"id\"]}') for m in ms]" \
	  || { echo "llama-router not reachable on :$${LLAMA_ROUTER_PORT:-8077} — start it: make llama-router-up"; exit 1; }

llama-router-small-model-proof:
	@python3 scripts/verify-small-model-residency.py

# --- OpenMRS module & ESM builds ---
chartsearch-build: querystore-build
	cd targets/chartsearchai && mvn -DskipTests -B package
	mkdir -p artifacts/openmrs/modules artifacts/chartsearchai-local/module-provenance
	rm -f artifacts/openmrs/modules/chartsearchai-*.omod artifacts/chartsearchai-local/module-provenance/chartsearchai-*.omod.provenance.json
	cp targets/chartsearchai/omod/target/chartsearchai-*.omod artifacts/openmrs/modules/
	@omod="$$(ls artifacts/openmrs/modules/chartsearchai-*.omod | head -n 1)" && \
	./scripts/artifact-provenance.py write --repo targets/chartsearchai \
	  --artifact "$$omod" \
	  --manifest "artifacts/chartsearchai-local/module-provenance/$$(basename "$$omod").provenance.json"
	@ls -la artifacts/openmrs/modules/chartsearchai-*.omod

querystore-build:
	cd targets/querystore && mvn -DskipTests -B install
	mkdir -p artifacts/openmrs/modules artifacts/chartsearchai-local/module-provenance
	rm -f artifacts/openmrs/modules/querystore-*.omod artifacts/chartsearchai-local/module-provenance/querystore-*.omod.provenance.json
	cp targets/querystore/omod/target/querystore-*.omod artifacts/openmrs/modules/
	@omod="$$(ls artifacts/openmrs/modules/querystore-*.omod | head -n 1)" && \
	./scripts/artifact-provenance.py write --repo targets/querystore \
	  --artifact "$$omod" \
	  --manifest "artifacts/chartsearchai-local/module-provenance/$$(basename "$$omod").provenance.json"
	@ls -la artifacts/openmrs/modules/querystore-*.omod

openmrs-source-pair-build: chartsearch-build

openmrs-source-pair-test:
	./scripts/openmrs-source-pair-test.sh

repository-lines-check:
	./scripts/verify-repository-lines.sh

repository-lines-pr-check:
	./scripts/verify-repository-lines.sh --allow-workspace-branch

deployed-sources-check: repository-lines-check
	python3 scripts/chartsearch-smoke.py --identity-only

chartsearch-smoke:
	@python3 scripts/chartsearch-smoke.py --username eval-doctor --clear-after \
	  $(if $(PATIENT),--patient $(PATIENT)) --output artifacts/chartsearchai-local/smoke.json

chartsearch-esm-build:
	@./scripts/chartsearch-esm-build.sh
	@./scripts/artifact-provenance.py write --repo targets/chartsearchai-esm \
	  --artifact artifacts/openmrs/spa-custom \
	  --manifest artifacts/openmrs/chartsearchai-esm.provenance.json

chartsearch-esm-dev:
	@if [ ! -d targets/chartsearchai-esm/node_modules ]; then \
	  echo "==> installing ESM deps"; \
	  (cd targets/chartsearchai-esm && yarn install); \
	fi
	@cd targets/chartsearchai-esm && yarn start --backend=http://127.0.0.1:$${SANDBOX_OPENMRS_PORT:-8088} --spa-path=/openmrs/spa --api-url=/openmrs

# --- Med Agent Hub (targeted build / recreate inside the clinical sandbox) ---
med-agent-hub-build:
	@env_arg=""; [ -f artifacts/clinical-sandbox/sandbox.env ] && env_arg="--env-file artifacts/clinical-sandbox/sandbox.env"; \
	HUB_BUILD_REVISION=$$(git -C targets/med-agent-hub rev-parse HEAD) \
	  docker compose $$env_arg -f compose/clinical-sandbox.yml build med-agent-hub

med-agent-hub-up:
	@if [ "$$(id -u)" = "0" ]; then \
	  echo "ERROR: med-agent-hub-up must run as a non-root host user." >&2; \
	  echo "  Root would map UID 0 into the container and defeat its non-root runtime." >&2; \
	  exit 1; \
	fi
	@if [ ! -f targets/med-agent-hub/server/levels.yaml ]; then \
	  echo "ERROR: targets/med-agent-hub/server/levels.yaml is missing."; \
	  echo "  The hub bind-mounts it read-only; without it the hub 500s on every request."; \
	  echo "  Fix: git submodule update --init targets/med-agent-hub"; \
	  exit 1; \
	fi
	@curl -fsS -m 3 "http://127.0.0.1:$${LLAMA_ROUTER_PORT:-8077}/v1/models" >/dev/null 2>&1 \
	  || echo "WARN: llama-router (:$${LLAMA_ROUTER_PORT:-8077}) not reachable — start it with 'make llama-router-up' or 'make sandbox-up'."
	@override_source_set=$${QUERYSTORE_BASE_URL+x}; override_source=$${QUERYSTORE_BASE_URL-}; \
	  override_user_set=$${QUERYSTORE_USERNAME+x}; override_user=$${QUERYSTORE_USERNAME-}; \
	  override_password_set=$${QUERYSTORE_PASSWORD+x}; override_password=$${QUERYSTORE_PASSWORD-}; \
	  override_timezone_set=$${HUB_TIMEZONE+x}; override_timezone=$${HUB_TIMEZONE-}; \
	  override_anchor_set=$${HUB_ANCHOR+x}; override_anchor=$${HUB_ANCHOR-}; \
	  override_llm_set=$${MED_AGENT_LLM_BASE_URL+x}; override_llm=$${MED_AGENT_LLM_BASE_URL-}; \
	  override_conc_set=$${MED_AGENT_ROUTER_CONCURRENCY+x}; override_conc=$${MED_AGENT_ROUTER_CONCURRENCY-}; \
	  set -a; \
	  [ ! -f environments/clinical-sandbox/defaults.env ] || . ./environments/clinical-sandbox/defaults.env; \
	  [ ! -f artifacts/clinical-sandbox/sandbox.env ] || . ./artifacts/clinical-sandbox/sandbox.env; \
	  [ ! -f .env.sandbox ] || . ./.env.sandbox; \
	  [ -z "$$override_source_set" ] || QUERYSTORE_BASE_URL="$$override_source"; \
	  [ -z "$$override_user_set" ] || QUERYSTORE_USERNAME="$$override_user"; \
	  [ -z "$$override_password_set" ] || QUERYSTORE_PASSWORD="$$override_password"; \
	  [ -z "$$override_timezone_set" ] || HUB_TIMEZONE="$$override_timezone"; \
	  [ -z "$$override_anchor_set" ] || HUB_ANCHOR="$$override_anchor"; \
	  [ -z "$$override_llm_set" ] || MED_AGENT_LLM_BASE_URL="$$override_llm"; \
	  [ -z "$$override_conc_set" ] || MED_AGENT_ROUTER_CONCURRENCY="$$override_conc"; \
	  [ -n "$$override_source_set" ] || QUERYSTORE_BASE_URL=$${QUERYSTORE_BASE_URL:-http://backend:8080/openmrs}; \
	  [ -n "$$override_user_set" ] || QUERYSTORE_USERNAME=$${QUERYSTORE_USERNAME:-$${CHARTSEARCH_ADMIN_USER:-admin}}; \
	  [ -n "$$override_password_set" ] || QUERYSTORE_PASSWORD=$${QUERYSTORE_PASSWORD:-$${CHARTSEARCH_ADMIN_PASSWORD:-Admin123}}; \
	  set +a; \
	  env_arg=""; [ -f artifacts/clinical-sandbox/sandbox.env ] && env_arg="--env-file artifacts/clinical-sandbox/sandbox.env"; \
	  HUB_BUILD_REVISION=$$(git -C targets/med-agent-hub rev-parse HEAD) \
	  MED_AGENT_HUB_UID=$$(id -u) MED_AGENT_HUB_GID=$$(id -g) \
	  docker compose $$env_arg -f compose/clinical-sandbox.yml up -d --build med-agent-hub
	@hub_container="$${MED_AGENT_HUB_CONTAINER:-$${SANDBOX_CONTAINER_PREFIX:-clinical-sandbox}-med-agent-hub}"; \
	  ready=0; for i in $$(seq 1 60); do \
	    status=$$(docker inspect -f '{{.State.Health.Status}}' "$$hub_container" 2>/dev/null || echo missing); \
	    if [ "$$status" = healthy ]; then echo "    $$hub_container healthy after $$i s"; ready=1; break; fi; \
	    sleep 1; \
	  done; \
	  if [ "$$ready" != 1 ]; then \
	    echo "ERROR: $$hub_container did not become healthy within 60s" >&2; \
	    docker compose -f compose/clinical-sandbox.yml logs --tail=80 med-agent-hub >&2; \
	    exit 1; \
	  fi; \
	  docker exec "$$hub_container" python -c "from pathlib import Path; p=Path('/app/trace/.write-probe'); p.write_text('ok'); p.unlink()"

med-agent-hub-logs:
	@env_arg=""; [ -f artifacts/clinical-sandbox/sandbox.env ] && env_arg="--env-file artifacts/clinical-sandbox/sandbox.env"; \
	docker compose $$env_arg -f compose/clinical-sandbox.yml logs -f --tail=200 med-agent-hub

med-agent-hub-restart:
	@env_arg=""; [ -f artifacts/clinical-sandbox/sandbox.env ] && env_arg="--env-file artifacts/clinical-sandbox/sandbox.env"; \
	docker compose $$env_arg -f compose/clinical-sandbox.yml restart med-agent-hub

med-agent-hub-test:
	docker run --rm -v $(CURDIR)/targets/med-agent-hub:/app -w /app python:3.11-slim \
		sh -c "pip install --quiet --root-user-action=ignore fastapi httpx psutil python-dotenv pyyaml pytest && python -m pytest -q tests/test_bridge.py tests/test_kb.py"

chartsearch-test:
	@./scripts/test-chartsearchai.sh

querystore-test:
	@./scripts/test-querystore.sh unit

querystore-test-integration:
	@./scripts/test-querystore.sh mysql-integration

chartsearch-configure:
	@./scripts/chartsearch-configure.sh

querystore-configure:
	@./scripts/querystore-configure.sh

querystore-reindex:
	@./scripts/querystore-reindex.sh

querystore-recreate-index: querystore-build
	@ALLOW_QUERYSTORE_INDEX_RESET=$(ALLOW_QUERYSTORE_INDEX_RESET) ./scripts/querystore-recreate-index.sh

chartsearch-backend:
	@if [ -z "$(BACKEND)" ]; then echo "usage: make chartsearch-backend BACKEND=mysql|lucene|elasticsearch"; exit 1; fi
	@case "$(BACKEND)" in mysql|lucene|elasticsearch) ;; *) echo "BACKEND must be mysql|lucene|elasticsearch (got: $(BACKEND))"; exit 1;; esac
	@echo "==> querystore.backend -> $(BACKEND)"
	@set -a; \
	  [ ! -f environments/clinical-sandbox/defaults.env ] || . ./environments/clinical-sandbox/defaults.env; \
	  [ ! -f artifacts/clinical-sandbox/sandbox.env ] || . ./artifacts/clinical-sandbox/sandbox.env; \
	  [ ! -f .env.sandbox ] || . ./.env.sandbox; \
	  set +a; \
	  prefix="$${SANDBOX_CONTAINER_PREFIX:-clinical-sandbox}"; \
	  env_arg=""; [ -f artifacts/clinical-sandbox/sandbox.env ] && env_arg="--env-file artifacts/clinical-sandbox/sandbox.env"; \
	  docker exec "$${prefix}-openmrs-db" mariadb -u"$${OMRS_DB_USER:-openmrs}" -p"$${OMRS_DB_PASSWORD}" "$${OMRS_DB_NAME:-openmrs}" \
	    -e "INSERT INTO global_property (property,property_value,uuid) VALUES ('querystore.backend','$(BACKEND)',UUID()) ON DUPLICATE KEY UPDATE property_value='$(BACKEND)'"; \
	  if [ "$(BACKEND)" = "elasticsearch" ]; then \
	    docker exec "$${prefix}-openmrs-db" mariadb -u"$${OMRS_DB_USER:-openmrs}" -p"$${OMRS_DB_PASSWORD}" "$${OMRS_DB_NAME:-openmrs}" \
	      -e "INSERT INTO global_property (property,property_value,uuid) VALUES ('querystore.bootstrap.autostart','true',UUID()) ON DUPLICATE KEY UPDATE property_value='true'"; \
	    docker compose $$env_arg -f compose/clinical-sandbox.yml up -d elasticsearch; \
	  fi; \
	  docker compose $$env_arg -f compose/clinical-sandbox.yml up -d --force-recreate backend; \
	  observed=0; for i in $$(seq 1 60); do \
	    s=$$(docker inspect -f '{{.State.Health.Status}}' "$${prefix}-openmrs-backend" 2>/dev/null || echo starting); \
	    if [ "$$s" = "healthy" ]; then echo "    healthy after $$((i*5))s on $(BACKEND)"; observed=1; break; fi; \
	    sleep 5; \
	  done; \
	  if [ "$$observed" != "1" ]; then echo "ERROR: backend not healthy after 5 min" >&2; exit 1; fi
	@$(MAKE) querystore-configure chartsearch-configure

chartsearch-doctor:
	@set -a; \
	  [ ! -f environments/clinical-sandbox/defaults.env ] || . ./environments/clinical-sandbox/defaults.env; \
	  [ ! -f .env.sandbox ] || . ./.env.sandbox; \
	  set +a; \
	echo "Raw llama.cpp models:"; \
	curl -fsS -m 5 "http://127.0.0.1:$${LLAMA_ROUTER_PORT:-8077}/v1/models" \
	  | python3 -c "import sys,json; [print(f'  - {m[\"id\"]}') for m in json.load(sys.stdin).get('data',[])]"; \
	echo "Hub product profiles:"; \
	curl -fsS -m 5 "http://127.0.0.1:$${SANDBOX_HUB_PORT:-18081}/v1/models" \
	  | python3 -c "import sys,json; [print(f'  - {m.get(\"label\", m[\"id\"])} ({m[\"id\"]}): available={m.get(\"available\")} default={m.get(\"default\")}') for m in json.load(sys.stdin).get('data',[]) if m.get('visibility') == 'product']"; \
	echo ""; \
	echo "Module status:"; \
	curl -fsS -u "$${CHARTSEARCH_ADMIN_USER:-admin}:$${CHARTSEARCH_ADMIN_PASSWORD:-Admin123}" \
	  "http://127.0.0.1:$${SANDBOX_OPENMRS_PORT:-8088}/openmrs/ws/rest/v1/module/chartsearchai?v=custom:(uuid,started,version)" \
	  | python3 -c "import sys,json; d=json.load(sys.stdin); print(f'  chartsearchai {d.get(\"version\",\"?\")} started={d.get(\"started\")}')" \
	  || echo "  module not found (backend may still be starting, or chartsearchai .omod not in artifacts/openmrs/modules/)"

# --- Remote Catalyst VM operations (docs/catalyst-demo-operations.md; local uses PROFILES=analytics) ---
catalyst-mvp-up:
	./scripts/catalyst-mvp.sh up

catalyst-mvp-external:
	MVP_MODEL_BACKEND=external ./scripts/catalyst-mvp.sh boot

catalyst-mvp-seed:
	./scripts/catalyst-mvp.sh seed

catalyst-mvp-warm:
	./scripts/catalyst-mvp.sh warm

catalyst-mvp-health:
	./scripts/catalyst-mvp.sh health

catalyst-smoke: catalyst-mvp-health
	@python3 scripts/catalyst-smoke.py --output artifacts/catalyst-local/smoke.json

catalyst-mvp-restart:
	./scripts/catalyst-mvp.sh restart

catalyst-mvp-down:
	./scripts/catalyst-mvp.sh down

catalyst-mvp-reset:
	./scripts/catalyst-mvp.sh reset

catalyst-superset-status:
	./scripts/catalyst-mvp.sh superset-status

catalyst-superset-import:
	./scripts/catalyst-mvp.sh superset-import

catalyst-mvp-ui-update:
	./scripts/catalyst-mvp.sh ui-update

catalyst-mvp-source-update:
	./scripts/catalyst-mvp.sh source-update

# --- Validation Harness delegation & evaluation runs ---
validate-preflight:
	./scripts/validate-preflight.sh $(SET) $(TIER)

validate-dashboard:
	$(UV) --directory $(HARNESS) run python scripts/validate-dashboard.py --ensure

validate-run:
	HUB_ANCHOR=$(REFERENCE_DATE) $(MAKE) med-agent-hub-up
	CHARTSEARCHAI_REFERENCE_DATE=$(REFERENCE_DATE) CHARTSEARCH_HUB_ENDPOINT_URL=$${CHARTSEARCH_HUB_ENDPOINT_URL:-http://med-agent-hub:8080/v1/chat/completions} $(MAKE) chartsearch-configure
	$(UV) --directory $(HARNESS) run harness-cli validate run $(SET) --reference-date $(REFERENCE_DATE) \
		--trace-file "$(TRACE_FILE)" $(if $(VALIDATE_DATA_ROOT),--data-root "$(VALIDATE_DATA_ROOT)") \
		$(if $(CORPUS_PROVENANCE),--corpus-provenance "$(CORPUS_PROVENANCE)",) \
		$(if $(RESUME),--resume "$(abspath $(RESUME))",)

load-test:
	$(UV) --directory $(HARNESS) run python -m harness.load run --target $(or $(TARGET),openmrs_test)
orphan-fk-check:
	$(UV) --directory $(HARNESS) run python -m harness.transform.orphan_fk --target $(or $(TARGET),openmrs_test) $(if $(ALLOW_ORPHANS),--allow-orphans)
import-smoke:
	$(UV) --directory $(HARNESS) run python -m harness.import_smoke --target $(or $(TARGET),openmrs_test)
completeness-check:
	$(UV) --directory $(HARNESS) run python -m harness.transform.completeness

ciel-fetch:
	$(UV) --directory $(HARNESS) run bash scripts/fetch-ciel-release.sh --version $(CIEL_VERSION)

test:
	python3 -m unittest discover -s tests -v
	$(UV) run --project $(HARNESS) --extra dev python -m pytest tests/operations tests/review

# --- Review process (specs/review-process.md) ---
REVIEW_REPOS ?= . targets/chartsearchai targets/chartsearchai-esm targets/querystore targets/med-agent-hub targets/validation-harness

review-hooks-install:
	@for d in $(REVIEW_REPOS); do \
	  git -C $$d config core.hooksPath $(CURDIR)/review/hooks && echo "$$d: hooks from review/hooks"; \
	  [ "$$d" = . ] || review/bin/probe --repo $$d --baseline; \
	done

REVIEW_ARGS = $(if $(REPOSITORY),--repository $(REPOSITORY)) $(if $(FIX),--fix) $(if $(PR),--pr $(PR)) $(if $(REPO),--repo $(REPO)) $(if $(AGENT),--agent $(AGENT)) \
	$(if $(EFFORT),--effort $(EFFORT)) $(if $(ROUNDS),--rounds $(ROUNDS)) $(if $(STACK),--stack) \
	$(if $(NO_REVIEW),--no-review) \
	$(if $(THREADS_UNTIL),--threads-until $(THREADS_UNTIL)) $(if $(NO_CONSUMER),--no-consumer) \
	$(if $(CONSUMER_HEAD),--consumer-head $(CONSUMER_HEAD)) $(if $(CONSUMER_REPO),--consumer-repo $(CONSUMER_REPO)) \
	$(if $(HEAD),--head $(HEAD)) $(if $(BASE),--base $(BASE))

review: export REVIEW_MODEL ?= $(MODEL)
review: export REVIEW_REASONING ?= $(REASONING)
review:
	review/bin/review.py $(REVIEW_ARGS)

review-replies:
	review/bin/review.py $(REVIEW_ARGS) --replies

run-eval:
	python3 scripts/run-eval.py $(if $(FULL),--full) $(if $(filter command line,$(origin SET)),--set $(SET)) \
		$(if $(PROFILES),--profiles $(PROFILES)) $(if $(BASELINE),--baseline $(BASELINE)) \
		$(if $(DATA_ROOT),--data-root $(abspath $(DATA_ROOT))) $(if $(L5_RESUME),--resume $(L5_RESUME)) \
		$(if $(AGENT),--agent $(AGENT)) $(if $(JUDGE_PASSES),--judge-passes $(JUDGE_PASSES)) \
		$(if $(REJUDGE),--rejudge $(REJUDGE)) $(if $(ADD_JUDGES),--add-judges $(ADD_JUDGES)) \
		$(foreach j,$(JUDGES),--judge $(j)) $(if $(BLIND),--blind)
