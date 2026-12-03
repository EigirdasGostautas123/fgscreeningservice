import requests

import app as app_module
import screening


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def fake_post(url, json, timeout):
    host = url.split("://", 1)[1].split("/", 1)[0].split(":")[0]

    service = {
        "amount-service": "amount",
        "blocklist-service": "blocklist",
        "velocity-service": "velocity",
        "card-total-service": "card_total",
    }.get(host)

    rows = []

    for tx in json["items"].split(","):
        amount, card, _country = tx.split("-")
        reason = None

        if service == "amount" and int(amount) > 5600:
            reason = "amount over threshold"

        elif service == "blocklist" and card in {
            "3456", "4567", "5678", "6789"
        }:
            reason = "card on blocklist"

        rows.append({
            "transaction": tx,
            "reason": reason
        })

    return FakeResponse({"results": rows})

URLS = {
    "amount": "http://amount-service:8080",
    "blocklist": "http://blocklist-service:8080",
    "velocity": "http://velocity-service:8080",
    "card_total": "http://card-total-service:8080",
}


def test_health_endpoint():
    response = app_module.app.test_client().get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_screen_requires_items_field():
    response = app_module.app.test_client().post("/screen", json={})
    assert response.status_code == 400
    assert "items" in response.get_json()["error"]


def test_screen_rejects_non_string_items():
    response = app_module.app.test_client().post("/screen", json={"items": ["100-1234-UK"]})
    assert response.status_code == 400
    assert "comma-separated string" in response.get_json()["error"]


def test_screen_endpoint_returns_combined_results(monkeypatch):
    monkeypatch.setattr(app_module, "SERVICE_URLS", URLS)
    monkeypatch.setattr(screening.requests, "post", fake_post)
    response = app_module.app.test_client().post(
        "/screen", json={"items": "500-1234-UK,6000-4567-DE"}
    )
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["total_checked"] == 2
    assert payload["flagged"] == 1
    assert payload["results"][1]["reason"] == "amount over threshold; card on blocklist"


def test_check_service_failure_returns_error_not_partial_ok(monkeypatch):
    monkeypatch.setattr(app_module, "SERVICE_URLS", URLS)

    def fail_request(*_args, **_kwargs):
        raise requests.ConnectionError("test outage")

    monkeypatch.setattr(screening.requests, "post", fail_request)
    response = app_module.app.test_client().post(
        "/screen", json={"items": "100-1234-UK"}
    )
    assert response.status_code == 503
    assert response.get_json()["service"] in {"amount", "blocklist", "velocity", "card_total"}
    assert "unavailable" in response.get_json()["error"]
