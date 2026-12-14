from fastapi.testclient import TestClient

import main

c = TestClient(main.app)


def setup_function():
    c.post("/chaos", json={"error_rate": 0, "extra_latency_ms": 0})


def test_checkout_ok_and_counted():
    r = c.post("/checkout")
    assert r.status_code == 200 and r.json()["order_id"].startswith("ord-")
    assert 'http_requests_total{route="/checkout",status="200"}' in c.get("/metrics").text


def test_chaos_errors():
    c.post("/chaos", json={"error_rate": 1})
    assert c.post("/checkout").status_code == 502
    assert 'status="502"' in c.get("/metrics").text


def test_latency_histogram_has_slo_bucket():
    c.post("/checkout")
    assert 'le="0.3"' in c.get("/metrics").text


def test_chaos_validation():
    assert c.post("/chaos", json={"error_rate": 2}).status_code == 422
