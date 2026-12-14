# observability-slo

[![CI](https://github.com/yotambt1/observability-slo/actions/workflows/ci.yml/badge.svg)](https://github.com/yotambt1/observability-slo/actions/workflows/ci.yml) ![License: MIT](https://img.shields.io/badge/license-MIT-blue)

A complete observability stack around one service, built the way SRE teams run it: **SLOs with error budgets**, and alerts on how fast the budget burns instead of on raw thresholds. All three signals are connected: metrics, logs and traces. Everything runs locally with one command, and CI spins it up and checks it end to end.

```mermaid
flowchart LR
  LG[load generator] --> APP[checkout<br/>FastAPI]
  APP -->|/metrics| PROM[Prometheus<br/>SLO rules]
  APP -->|OTLP traces + logs| OTEL[OTel Collector]
  OTEL --> TEMPO[Tempo]
  OTEL -->|OTLP| LOKI[Loki]
  PROM --> AM[Alertmanager<br/>page / ticket]
  PROM & LOKI & TEMPO --> GRAF[Grafana]
  LOKI -. trace_id .-> TEMPO
  TEMPO -. logs for this trace .-> LOKI
```

## Run it

```bash
make up            # everything + a load generator
make break-errors  # 20% of checkouts fail
make heal
make down
```
Grafana: http://localhost:3000 → **SLOs / checkout – SLOs & error budget** (admin / admin)

## The SLOs

| SLO | Target | SLI |
|---|---|---|
| Availability | 99.5% of requests succeed | `5xx / all requests` |
| Latency | 99% of requests under 300 ms | `1 - (requests ≤ 0.3 s / all requests)` from the histogram |

Alerts follow the **multi-window, multi-burn-rate** method (Google SRE Workbook, *Alerting on SLOs*):

| Alert | Fires when | Means | Action |
|---|---|---|---|
| `…FastBurn` | burn rate > 14.4× over **1h and 5m** | 30-day budget gone in ~2 days | **page** |
| `…SlowBurn` | burn rate > 6× over **6h and 30m** | budget gone in ~5 days | **ticket** |

The long window keeps a short blip from paging anyone. The short window makes the alert clear soon after the problem is fixed. Alertmanager routes pages and tickets to different receivers.

The rules are **generated** by [`scripts/gen_slo_rules.py`](scripts/gen_slo_rules.py), so the windows and thresholds can't drift apart. CI fails if the committed YAML doesn't match the generator.

### The alerts have unit tests
[`prometheus/tests/slo-rules.test.yml`](prometheus/tests/slo-rules.test.yml) runs with `promtool test rules`:
- **9% errors for an hour** → page *and* ticket
- **0.1% errors** → no alerts; 80% of the budget left after an hour
- **10% slow requests** → ticket, but no page
- **a 3-minute spike** → no page, because the 1-hour window absorbs it

## Metrics, logs and traces, connected
- The app writes logs through OpenTelemetry, so each log line carries its `trace_id`. In Grafana you can click from a log line to its trace in Tempo, and from a trace to the logs written during it.
- Traces show where the time goes: `reserve-stock` → `charge-card` (the payment provider, where `/chaos` injects failures and latency).
- The SLO metrics come from the app's own Prometheus histogram, with buckets chosen so 300 ms is a bucket edge.

## CI
| Job | Checks |
|---|---|
| app | ruff, pytest |
| rules-and-configs | generated rules up to date; `promtool check config/rules`; **`promtool test rules`**; OTel Collector `validate`; Loki `-verify-config`; compose file |
| e2e | `docker compose up`, then [`scripts/e2e.sh`](scripts/e2e.sh): target up → SLI values → alert rules loaded → logs in Loki → traces in Tempo → Grafana datasources healthy → injected errors push the SLI over the page threshold |

## Notes
- The error budget in the demo is computed over **1 day** so the gauge moves; real SLOs use 28–30 days.
- OpenTelemetry Python 1.46 moved the logs API (`opentelemetry.logs`, `opentelemetry.sdk.logs`) and the logging bridge (`opentelemetry-instrumentation-logging`); the app uses the new locations.
- Runbooks: [`docs/runbooks.md`](docs/runbooks.md)
