"""checkout: a small service instrumented three ways.

- Metrics: Prometheus client (/metrics), scraped directly. The SLOs are built on these.
- Traces:  OpenTelemetry -> collector -> Tempo
- Logs:    OpenTelemetry logs (carrying trace_id) -> collector -> Loki
"""

import logging
import os
import random
import time

from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field

SERVICE = os.getenv("OTEL_SERVICE_NAME", "checkout")
OTLP_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "")  # empty = telemetry export off (tests)

log = logging.getLogger(SERVICE)
log.setLevel(logging.INFO)

app = FastAPI(title=SERVICE)


def setup_otel() -> None:
    # OTel Python 1.46+: logs API is opentelemetry.logs / sdk.logs, and the stdlib
    # logging bridge lives in opentelemetry-instrumentation-logging.
    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.instrumentation.logging.handler import LoggingHandler
    from opentelemetry.logs import set_logger_provider
    from opentelemetry.sdk.logs import LoggerProvider
    from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    resource = Resource.create({"service.name": SERVICE, "deployment.environment": "demo"})
    tp = TracerProvider(resource=resource)
    tp.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(tp)

    lp = LoggerProvider(resource=resource)
    lp.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
    set_logger_provider(lp)
    log.addHandler(LoggingHandler(level=logging.INFO, logger_provider=lp))

    FastAPIInstrumentor.instrument_app(app, excluded_urls="metrics,healthz")


if OTLP_ENDPOINT:
    setup_otel()

# Buckets include 0.3 because the latency SLO is "99% of requests under 300 ms".
LATENCY = Histogram(
    "http_request_duration_seconds",
    "Request latency",
    ["route"],
    buckets=(0.05, 0.1, 0.2, 0.3, 0.5, 1.0, 2.0, 5.0),
)
REQUESTS = Counter("http_requests_total", "Requests", ["route", "status"])

CHAOS = {"error_rate": 0.0, "extra_latency_ms": 0}


class Chaos(BaseModel):
    error_rate: float = Field(0.0, ge=0, le=1)
    extra_latency_ms: int = Field(0, ge=0, le=5000)


@app.middleware("http")
async def measure(request: Request, call_next):
    if request.url.path in ("/metrics", "/healthz"):
        return await call_next(request)
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        route = request.scope.get("route")
        path = route.path if route else "unmatched"
        LATENCY.labels(path).observe(time.perf_counter() - start)
        REQUESTS.labels(path, str(status)).inc()


def _tracer():
    from opentelemetry import trace

    return trace.get_tracer(SERVICE)


@app.post("/checkout")
def checkout():
    with _tracer().start_as_current_span("reserve-stock"):
        time.sleep(random.uniform(0.005, 0.03))
    with _tracer().start_as_current_span("charge-card") as span:
        delay = random.uniform(0.02, 0.12) + CHAOS["extra_latency_ms"] / 1000
        time.sleep(delay)
        span.set_attribute("payment.provider", "demo-pay")
        if random.random() < CHAOS["error_rate"]:
            span.set_attribute("error", True)
            log.error("payment provider timed out after %.0f ms", delay * 1000)
            raise HTTPException(502, "payment provider error")
    order_id = f"ord-{random.randint(100000, 999999)}"
    log.info("order placed %s", order_id)
    return {"order_id": order_id}


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.post("/chaos")
def set_chaos(c: Chaos):
    CHAOS.update(c.model_dump())
    log.warning("chaos settings changed: %s", CHAOS)
    return CHAOS


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
