"""
Ingestion service: subscribes to camera MQTT topics, stores images,
runs AI prediction inline, and generates notifications.
"""

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt
import psycopg2
import psycopg2.extras
import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("ingestion")

# ── Configuration ────────────────────────────────────────────────────
CERTS_DIR = Path(__file__).resolve().parent.parent / "certs"
CA_CERT = str(CERTS_DIR / "ca" / "ca.crt")
BROKER_CERT = str(CERTS_DIR / "broker" / "broker.crt")
BROKER_KEY = str(CERTS_DIR / "broker" / "broker.key")

BROKER_HOST = "localhost"
BROKER_PORT = 8883

DB_HOST = "localhost"
DB_PORT = 5432
DB_NAME = "greenhouse"
DB_USER = "greenhouse"
DB_PASS = "greenhouse"

IMAGE_DIR = Path(__file__).resolve().parent.parent / "images"
AI_API_URL = "http://localhost:8000/api/predict"

CONFIDENCE_ALERT = 0.85
CONFIDENCE_REVIEW = 0.50


# ── Database ─────────────────────────────────────────────────────────
def get_db():
    return psycopg2.connect(
        host=DB_HOST, port=DB_PORT,
        dbname=DB_NAME, user=DB_USER, password=DB_PASS,
    )


def ensure_device(db, device_id, mac_address=None):
    with db.cursor() as cur:
        cur.execute(
            """INSERT INTO devices (device_id, mac_address, last_seen, status)
               VALUES (%s, %s, NOW(), 'online')
               ON CONFLICT (device_id) DO UPDATE SET
                   last_seen = NOW(), status = 'online'""",
            (device_id, mac_address),
        )
    db.commit()


def save_capture(db, device_id, file_path, size_bytes, captured_at):
    with db.cursor() as cur:
        cur.execute(
            """INSERT INTO captures (captured_at, device_id, file_path, size_bytes)
               VALUES (%s, %s, %s, %s)
               RETURNING id""",
            (captured_at, device_id, str(file_path), size_bytes),
        )
        capture_id = cur.fetchone()[0]
    db.commit()
    return capture_id


def save_prediction(db, capture_id, device_id, result):
    with db.cursor() as cur:
        cur.execute(
            """INSERT INTO predictions
                   (capture_id, device_id,
                    predicted_class, confidence, top_3, inference_ms)
               VALUES (%s, %s, %s, %s, %s, %s)
               RETURNING id""",
            (capture_id, device_id,
             result["prediction"], result["confidence"],
             json.dumps(result.get("top_3", [])),
             result.get("inference_time_ms")),
        )
        prediction_id = cur.fetchone()[0]
    db.commit()
    return prediction_id


def save_notification(db, device_id, prediction_id, predicted_class, confidence):
    with db.cursor() as cur:
        cur.execute(
            """INSERT INTO notifications
                   (device_id, prediction_id, predicted_class, confidence)
               VALUES (%s, %s, %s, %s)""",
            (device_id, prediction_id, predicted_class, confidence),
        )
    db.commit()
    log.warning("ALERT: %s on %s (confidence=%.2f)", predicted_class, device_id, confidence)


# ── AI Prediction ────────────────────────────────────────────────────
def predict_image(image_path: Path) -> dict | None:
    try:
        with open(image_path, "rb") as f:
            resp = requests.post(
                AI_API_URL,
                files={"file": (image_path.name, f, "image/jpeg")},
                timeout=30,
            )
        if resp.status_code == 200:
            return resp.json()
        log.error("AI API returned %d: %s", resp.status_code, resp.text[:200])
    except requests.ConnectionError:
        log.warning("AI API not available at %s — skipping prediction", AI_API_URL)
    except Exception:
        log.exception("AI prediction failed")
    return None


# ── Image handling ───────────────────────────────────────────────────
def handle_image(db, device_id, payload):
    now = datetime.now(timezone.utc)
    ts = now.strftime("%Y%m%d_%H%M%S")

    device_dir = IMAGE_DIR / device_id
    device_dir.mkdir(parents=True, exist_ok=True)
    file_path = device_dir / f"{ts}.jpg"
    file_path.write_bytes(payload)

    log.info("Saved image: %s (%d bytes)", file_path.name, len(payload))

    ensure_device(db, device_id)
    capture_id = save_capture(db, device_id, file_path, len(payload), now)

    result = predict_image(file_path)
    if not result:
        return

    confidence = result["confidence"]
    predicted_class = result["prediction"]

    prediction_id = save_prediction(db, capture_id, device_id, result)

    if confidence >= CONFIDENCE_ALERT and predicted_class.lower() != "healthy":
        save_notification(db, device_id, prediction_id, predicted_class, confidence)
    elif confidence >= CONFIDENCE_REVIEW:
        log.info("Review: %s on %s (confidence=%.2f)", predicted_class, device_id, confidence)
    else:
        log.info("Low confidence: %s on %s (confidence=%.2f)", predicted_class, device_id, confidence)


# ── Status handling ──────────────────────────────────────────────────
def handle_status(db, device_id, payload):
    try:
        data = json.loads(payload.decode())
    except (json.JSONDecodeError, UnicodeDecodeError):
        log.warning("Invalid status payload from %s", device_id)
        return

    with db.cursor() as cur:
        cur.execute(
            """UPDATE devices SET
                   last_seen = NOW(),
                   status = %s,
                   ip_address = %s,
                   rssi = %s
               WHERE device_id = %s""",
            (data.get("status", "online"),
             data.get("ip"),
             data.get("rssi"),
             device_id),
        )
        if cur.rowcount == 0:
            ensure_device(db, device_id)
    db.commit()
    log.info("Status update from %s: %s", device_id, data.get("status"))


# ── MQTT callbacks ───────────────────────────────────────────────────
def on_connect(client, userdata, flags, rc, properties=None):
    if rc != 0:
        log.error("Connection failed: rc=%d", rc)
        return
    log.info("Connected to broker")
    client.subscribe("greenhouse/camera/+/image", qos=1)
    client.subscribe("greenhouse/camera/+/status", qos=1)
    log.info("Subscribed to greenhouse/camera/+/image and .../status")


def on_message(client, userdata, message):
    db = userdata["db"]
    parts = message.topic.split("/")
    if len(parts) != 4:
        return

    device_id = parts[2]
    msg_type = parts[3]

    if msg_type == "image":
        handle_image(db, device_id, message.payload)
    elif msg_type == "status":
        handle_status(db, device_id, message.payload)


# ── Main ─────────────────────────────────────────────────────────────
def main():
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)

    log.info("Connecting to database %s:%d/%s", DB_HOST, DB_PORT, DB_NAME)
    db = get_db()
    log.info("Database connected")

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id="ingestion-service",
        userdata={"db": db},
    )
    client.on_connect = on_connect
    client.on_message = on_message
    client.max_inflight_messages_set(20)

    client.tls_set(
        ca_certs=CA_CERT,
        certfile=BROKER_CERT,
        keyfile=BROKER_KEY,
    )

    client.connect(BROKER_HOST, BROKER_PORT)
    log.info("Ingestion service starting...")
    client.loop_forever()


if __name__ == "__main__":
    main()
