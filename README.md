# QUBCloud Fraud Detection – Screening Coordinator

This repository now contains the Task A screening coordinator. It validates the incoming batch, excludes malformed rows from downstream checks, calls the four independent check services concurrently and merges their findings.

## API

- `GET /health` returns `{"status":"ok"}`.
- `POST /screen` accepts JSON: `{"items":"5000-1234-UK,6000-4567-DE"}`.
- `/` also accepts the same POST request for compatibility.
- Missing `items` returns HTTP 400.
- If any check service is unavailable or times out, the coordinator fails the request with a clear non-2xx response. It never presents an incomplete check as `OK`.

## Environment

| Variable | Purpose | Default |
|---|---|---|
| `PORT` | HTTP port | `8070` |
| `AMOUNT_SERVICE_URL` | Amount service base URL | `http://amount-service:8080` |
| `BLOCKLIST_SERVICE_URL` | Blocklist service base URL | `http://blocklist-service:8080` |
| `VELOCITY_SERVICE_URL` | Velocity service base URL | `http://velocity-service:8080` |
| `CARD_TOTAL_SERVICE_URL` | Card-total service base URL | `http://card-total-service:8080` |
| `CHECK_TIMEOUT_SECONDS` | Per-service timeout | `30` |

## Local tests

```bash
pip install -r requirements.txt pytest
python -m pytest -q
```

The coordinator calls all four checks in parallel. Reasons are merged in the required order: amount, blocklist, velocity, card total.
