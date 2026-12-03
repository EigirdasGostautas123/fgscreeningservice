import os

from flask import Flask, jsonify, request

from screening import CheckServiceError, screen_batch

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = int(os.environ.get("MAX_CONTENT_LENGTH", str(5 * 1024 * 1024)))
PORT = int(os.environ.get("PORT", "8070"))
SERVICE_URLS = {
    "amount": os.environ.get("AMOUNT_SERVICE_URL", "http://amount-service:8080"),
    "blocklist": os.environ.get("BLOCKLIST_SERVICE_URL", "http://blocklist-service:8080"),
    "velocity": os.environ.get("VELOCITY_SERVICE_URL", "http://velocity-service:8080"),
    "card_total": os.environ.get("CARD_TOTAL_SERVICE_URL", "http://card-total-service:8080"),
}
CHECK_TIMEOUT = float(os.environ.get("CHECK_TIMEOUT_SECONDS", "30"))


@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return response


@app.get("/health")
def health():
    return jsonify({"status": "ok"})


@app.post("/")
@app.post("/screen")
def screen():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or "items" not in payload:
        return jsonify({"error": "Missing required JSON field: items"}), 400
    if not isinstance(payload["items"], str):
        return jsonify({"error": "Field 'items' must be a comma-separated string"}), 400
    try:
        result = screen_batch(payload["items"], SERVICE_URLS, timeout=CHECK_TIMEOUT)
        return jsonify(result)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except CheckServiceError as exc:
        return jsonify({"error": str(exc), "service": exc.service}), exc.status_code


@app.errorhandler(413)
def request_too_large(_error):
    return jsonify({"error": "Request body is too large"}), 413


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT)
