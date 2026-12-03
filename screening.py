"""Screening coordinator for the QUBCloud fraud-detection application."""

import re
from concurrent.futures import ThreadPoolExecutor

import requests

CHECK_ORDER = ("amount", "blocklist", "velocity", "card_total")
REASONS = {
    "amount": "amount over threshold",
    "blocklist": "card on blocklist",
    "velocity": "card velocity",
    "card_total": "card total over limit",
}


class CheckServiceError(Exception):
    """Raised when a required downstream check cannot produce a result."""

    def __init__(self, service, message, status_code=502):
        super().__init__(message)
        self.service = service
        self.status_code = status_code


def split_items(items):
    if not isinstance(items, str):
        raise ValueError("Field 'items' must be a comma-separated string")
    return [part.strip() for part in items.split(",") if part.strip()]


def parse_transaction(transaction):
    """Return parsed fields for a valid transaction, or None if malformed."""
    parts = transaction.split("-")
    if len(parts) != 3:
        return None
    amount_text, card, country = parts
    if not re.fullmatch(r"[0-9]+", amount_text) or int(amount_text) <= 0:
        return None
    if not re.fullmatch(r"[0-9]{4}", card):
        return None
    if not re.fullmatch(r"[A-Z]{2}", country):
        return None
    return {"amount": int(amount_text), "card": card, "country": country}


def _call_check_service(service, url, transactions, post_fn, timeout):
    if not url:
        raise CheckServiceError(service, f"No URL configured for {service} check service", 503)
    try:
        response = post_fn(
            f"{url.rstrip('/')}/check",
            json={"items": ",".join(transactions)},
            timeout=timeout,
        )
        response.raise_for_status()
        payload = response.json()
    except requests.Timeout as exc:
        raise CheckServiceError(service, f"{service} check service timed out", 504) from exc
    except requests.ConnectionError as exc:
        raise CheckServiceError(service, f"{service} check service is unavailable", 503) from exc
    except requests.RequestException as exc:
        raise CheckServiceError(service, f"{service} check service request failed", 502) from exc
    except (ValueError, TypeError) as exc:
        raise CheckServiceError(service, f"{service} check service returned invalid JSON", 502) from exc

    rows = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or len(rows) != len(transactions):
        raise CheckServiceError(service, f"{service} check service returned an unexpected result count", 502)

    reasons = []
    for expected, row in zip(transactions, rows):
        if not isinstance(row, dict) or row.get("transaction") != expected:
            raise CheckServiceError(service, f"{service} check service returned results in an unexpected order", 502)
        reason = row.get("reason")
        if reason is not None and not isinstance(reason, str):
            raise CheckServiceError(service, f"{service} check service returned an invalid reason", 502)
        reasons.append(reason)
    return reasons


def screen_batch(items, service_urls, post_fn=None, timeout=30):
    """Validate a batch, call all four checks concurrently and merge findings.

    A downstream failure fails the complete request. It never returns a partial
    decision that could incorrectly appear as OK.
    """
    if post_fn is None:
        post_fn = requests.post
    transactions = split_items(items)
    results = [None] * len(transactions)
    valid_indices = []
    valid_transactions = []

    for index, transaction in enumerate(transactions):
        if parse_transaction(transaction) is None:
            results[index] = {
                "transaction": transaction,
                "decision": "ERROR",
                "reason": "malformed transaction",
            }
        else:
            valid_indices.append(index)
            valid_transactions.append(transaction)

    if valid_transactions:
        service_reasons = {}
        with ThreadPoolExecutor(max_workers=len(CHECK_ORDER)) as executor:
            futures = {
                name: executor.submit(
                    _call_check_service,
                    name,
                    service_urls.get(name),
                    valid_transactions,
                    post_fn,
                    timeout,
                )
                for name in CHECK_ORDER
            }
            # Read results in the defined reason order, regardless of completion order.
            for name in CHECK_ORDER:
                service_reasons[name] = futures[name].result()

        for valid_position, original_index in enumerate(valid_indices):
            reasons = [
                service_reasons[name][valid_position]
                for name in CHECK_ORDER
                if service_reasons[name][valid_position]
            ]
            transaction = valid_transactions[valid_position]
            if reasons:
                results[original_index] = {
                    "transaction": transaction,
                    "decision": "SUSPICIOUS",
                    "reason": "; ".join(reasons),
                }
            else:
                results[original_index] = {"transaction": transaction, "decision": "OK"}

    flagged = sum(1 for row in results if row["decision"] == "SUSPICIOUS")
    return {"results": results, "total_checked": len(transactions), "flagged": flagged}
