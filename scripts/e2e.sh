#!/usr/bin/env bash
# End-to-end: metrics, logs and traces all arrive, SLO rules compute, and an
# injected failure shows up in the SLI. Run after `docker compose up -d`.
set -euo pipefail
P=http://localhost:9090; L=http://localhost:3100; T=http://localhost:3200; G=http://localhost:3000
fail() { echo "FAIL: $*"; exit 1; }
retry() { local n=$1; shift; for _ in $(seq 1 "$n"); do "$@" && return 0; sleep 5; done; return 1; }
promq() { curl -sf --get "$P/api/v1/query" --data-urlencode "query=$1"; }
has_value() { promq "$1" | python3 -c 'import json,sys; r=json.load(sys.stdin)["data"]["result"]; sys.exit(0 if r and r[0]["value"][1] not in ("NaN","") else 1)'; }

echo "1) checkout is up and scraped";            retry 36 has_value 'up{job="checkout"} == 1' || fail "checkout target not up"
echo "2) SLO recording rules produce values";    retry 36 has_value 'slo:availability:error_ratio_rate5m' || fail "no SLI values"
retry 12 has_value 'slo:latency:slow_ratio_rate5m' || fail "no latency SLI"
echo "3) SLO alert rules are loaded"
curl -sf "$P/api/v1/rules?type=alert" | grep -q SLOAvailabilityFastBurn || fail "alert rules missing"

echo "4) logs reach Loki over OTLP"
logs() { curl -sf --get "$L/loki/api/v1/query_range" --data-urlencode 'query={service_name="checkout"}' --data-urlencode "limit=5" | grep -q 'order placed'; }
retry 24 logs || fail "no checkout logs in Loki"

echo "5) traces reach Tempo"
traces() { curl -sf --get "$T/api/search" --data-urlencode 'q={resource.service.name="checkout"}' | grep -q traceID; }
retry 24 traces || fail "no checkout traces in Tempo"

echo "6) Grafana datasources are healthy"
for ds in prometheus loki tempo; do
  retry 12 sh -c "curl -sf -u admin:admin $G/api/datasources/uid/$ds/health | grep -q '\"status\":\"OK\"'" || fail "Grafana datasource $ds unhealthy"
done

echo "7) injected failures move the SLI"
curl -sf -XPOST localhost:8000/chaos -H 'content-type: application/json' -d '{"error_rate":0.5}' >/dev/null
burning() { promq 'slo:availability:error_ratio_rate5m > 0.072' | grep -q '"value"'; }
retry 36 burning || fail "error ratio did not cross the fast-burn threshold"
curl -sf -XPOST localhost:8000/chaos -H 'content-type: application/json' -d '{"error_rate":0}' >/dev/null

echo "All e2e checks passed."
