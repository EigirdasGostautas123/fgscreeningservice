from screening import CheckServiceError, parse_transaction, screen_batch


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def fake_post(url, json, timeout):
    from collections import Counter, defaultdict

    service = url.rsplit("/", 2)[-2]
    items = [part for part in json["items"].split(",") if part]
    cards = [tx.split("-")[1] for tx in items]
    velocity_counts = Counter(cards)
    card_totals = defaultdict(int)
    for tx in items:
        amount, card, _country = tx.split("-")
        card_totals[card] += int(amount)

    results = []
    for tx in items:
        amount, card, _country = tx.split("-")
        reason = None
        if service == "amount" and int(amount) > 5600:
            reason = "amount over threshold"
        elif service == "blocklist" and card in {"3456", "4567", "5678", "6789"}:
            reason = "card on blocklist"
        elif service == "velocity" and velocity_counts[card] > 2:
            reason = "card velocity"
        elif service == "card-total" and card_totals[card] > 8400:
            reason = "card total over limit"
        results.append({"transaction": tx, "reason": reason})
    return FakeResponse({"results": results})

URLS = {
    "amount": "http://amount",
    "blocklist": "http://blocklist",
    "velocity": "http://velocity",
    "card_total": "http://card-total",
}


def test_transaction_validation_rules():
    assert parse_transaction("500-1234-UK") == {"amount": 500, "card": "1234", "country": "UK"}
    for invalid in ["abc-1234-UK", "0-1234-UK", "500.5-1234-UK", "500-12-UK", "500-1234-uk", "500-1234", "500-1234-UK-extra"]:
        assert parse_transaction(invalid) is None


def test_coordinator_preserves_response_shape_and_malformed_rows():
    out = screen_batch("5000-1234-UK,abc-1234-UK,6000-4567-DE", URLS, post_fn=fake_post)
    assert out["total_checked"] == 3
    assert out["flagged"] == 1
    assert out["results"][0] == {"transaction": "5000-1234-UK", "decision": "OK"}
    assert out["results"][1] == {"transaction": "abc-1234-UK", "decision": "ERROR", "reason": "malformed transaction"}
    assert out["results"][2]["reason"] == "amount over threshold; card on blocklist"


def test_empty_batch_returns_zero_counts_without_calling_services():
    out = screen_batch("", URLS, post_fn=fake_post)
    assert out == {"results": [], "total_checked": 0, "flagged": 0}


def test_downstream_failure_never_returns_partial_ok_result():
    import requests

    def failing_post(*args, **kwargs):
        raise requests.ConnectionError("offline")

    try:
        screen_batch("100-1234-UK", URLS, post_fn=failing_post)
    except CheckServiceError as exc:
        assert exc.status_code == 503
        assert "unavailable" in str(exc)
    else:
        raise AssertionError("Expected a downstream service failure")


def test_full_assessment_worked_example_matches_expected_results():
    items = (
        "5000-1234-UK,6000-4567-DE,200-4567-US,100-2222-FR,"
        "150-2222-FR,120-2222-DE,5500-1234-UK,300-8888-UK"
    )
    out = screen_batch(items, URLS, post_fn=fake_post)
    assert out["total_checked"] == 8
    assert out["flagged"] == 7
    assert out["results"] == [
        {"transaction": "5000-1234-UK", "decision": "SUSPICIOUS", "reason": "card total over limit"},
        {"transaction": "6000-4567-DE", "decision": "SUSPICIOUS", "reason": "amount over threshold; card on blocklist"},
        {"transaction": "200-4567-US", "decision": "SUSPICIOUS", "reason": "card on blocklist"},
        {"transaction": "100-2222-FR", "decision": "SUSPICIOUS", "reason": "card velocity"},
        {"transaction": "150-2222-FR", "decision": "SUSPICIOUS", "reason": "card velocity"},
        {"transaction": "120-2222-DE", "decision": "SUSPICIOUS", "reason": "card velocity"},
        {"transaction": "5500-1234-UK", "decision": "SUSPICIOUS", "reason": "card total over limit"},
        {"transaction": "300-8888-UK", "decision": "OK"},
    ]


def test_multiple_reasons_follow_required_order():
    # Card 4567 is blocklisted, occurs three times, exceeds amount threshold on
    # the first row, and has a batch total above 8400.
    items = "6000-4567-DE,1500-4567-UK,1500-4567-US"
    out = screen_batch(items, URLS, post_fn=fake_post)
    assert out["results"][0]["reason"] == (
        "amount over threshold; card on blocklist; card velocity; card total over limit"
    )


def test_leading_zero_amount_is_still_a_positive_whole_number():
    assert parse_transaction("0005-1234-UK")["amount"] == 5
