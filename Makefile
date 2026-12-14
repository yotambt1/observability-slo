.PHONY: up down test rules e2e break-errors break-latency heal urls

up:            ## start everything (app, load generator, collector, Prometheus, Loki, Tempo, Grafana)
	docker compose up -d --build
	@$(MAKE) --no-print-directory urls

down:
	docker compose down -v

test:          ## unit tests for the app
	cd app && pytest -q

rules:         ## regenerate + unit-test the SLO rules
	python3 scripts/gen_slo_rules.py
	docker run --rm -v $(PWD)/prometheus:/p --entrypoint promtool prom/prometheus:v3.17.0 check rules /p/slo-rules.yml
	docker run --rm -v $(PWD)/prometheus:/p --entrypoint promtool prom/prometheus:v3.17.0 test rules /p/tests/slo-rules.test.yml

e2e:           ## end-to-end checks against the running stack
	./scripts/e2e.sh

break-errors:  ## 20% of checkouts fail -> burn rate shoots up
	curl -s -XPOST localhost:8000/chaos -H 'content-type: application/json' -d '{"error_rate":0.2}'; echo

break-latency: ## +400 ms per checkout -> latency SLO burns
	curl -s -XPOST localhost:8000/chaos -H 'content-type: application/json' -d '{"extra_latency_ms":400}'; echo

heal:
	curl -s -XPOST localhost:8000/chaos -H 'content-type: application/json' -d '{"error_rate":0,"extra_latency_ms":0}'; echo

urls:
	@echo "Grafana     http://localhost:3000  (dashboard: SLOs / checkout – SLOs & error budget)"
	@echo "Prometheus  http://localhost:9090/alerts"
	@echo "Alertmanager http://localhost:9093"
	@echo "checkout    http://localhost:8000/docs"
