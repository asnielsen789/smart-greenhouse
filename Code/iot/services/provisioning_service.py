import json
import logging
import subprocess
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

import paho.mqtt.client as mqtt

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("provisioning")

OPENSSL = r"C:\Program Files\Git\usr\bin\openssl.exe"
CERTS_DIR = Path(__file__).resolve().parent.parent / "certs"
CA_CERT = CERTS_DIR / "ca" / "ca.crt"
CA_KEY = CERTS_DIR / "ca" / "ca.key"
DEVICES_DIR = CERTS_DIR / "devices"
DB_PATH = Path(__file__).resolve().parent / "devices.db"

BROKER_HOST = "localhost"
BROKER_PORT = 8883
BROKER_EXTERNAL_HOST = "192.168.137.1"
BROKER_CERT = CERTS_DIR / "broker" / "broker.crt"
BROKER_KEY = CERTS_DIR / "broker" / "broker.key"

TOPIC_REQUEST = "greenhouse/provisioning/request"
TOPIC_RESPONSE_PREFIX = "greenhouse/provisioning/response"


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.execute("""
        CREATE TABLE IF NOT EXISTS devices (
            device_id   TEXT PRIMARY KEY,
            mac_address TEXT,
            cert_cn     TEXT,
            provisioned_at TEXT,
            last_seen   TEXT,
            status      TEXT DEFAULT 'provisioned'
        )
    """)
    db.commit()
    return db


def generate_device_cert(device_id: str) -> tuple[str, str]:
    cert_path = DEVICES_DIR / f"{device_id}.crt"
    key_path = DEVICES_DIR / f"{device_id}.key"

    cn = device_id
    csr_path = DEVICES_DIR / f"{device_id}.csr"

    subprocess.run([
        OPENSSL, "req", "-newkey", "rsa:2048", "-nodes",
        "-keyout", str(key_path),
        "-out", str(csr_path),
        "-subj", f"/C=DK/O=SmartGreenhouse/CN={cn}",
    ], check=True, capture_output=True)

    subprocess.run([
        OPENSSL, "x509", "-req",
        "-in", str(csr_path),
        "-CA", str(CA_CERT),
        "-CAkey", str(CA_KEY),
        "-CAcreateserial",
        "-out", str(cert_path),
        "-days", "365",
    ], check=True, capture_output=True)

    csr_path.unlink()

    cert_pem = cert_path.read_text()
    key_pem = key_path.read_text()
    return cert_pem, key_pem


def handle_provision_request(client: mqtt.Client, db: sqlite3.Connection, payload: dict):
    device_id = payload.get("device_id")
    mac = payload.get("mac_address", "unknown")

    if not device_id:
        log.warning("Provision request missing device_id, ignoring")
        return

    row = db.execute("SELECT device_id FROM devices WHERE device_id = ?", (device_id,)).fetchone()
    if row:
        log.info(f"Device {device_id} already provisioned, re-issuing cert")

    log.info(f"Provisioning device {device_id} (MAC: {mac})")

    try:
        cert_pem, key_pem = generate_device_cert(device_id)
    except subprocess.CalledProcessError as e:
        log.error(f"Certificate generation failed for {device_id}: {e}")
        return

    now = datetime.now(timezone.utc).isoformat()
    db.execute("""
        INSERT INTO devices (device_id, mac_address, cert_cn, provisioned_at, last_seen, status)
        VALUES (?, ?, ?, ?, ?, 'provisioned')
        ON CONFLICT(device_id) DO UPDATE SET
            mac_address = excluded.mac_address,
            provisioned_at = excluded.provisioned_at,
            last_seen = excluded.last_seen,
            status = 'provisioned'
    """, (device_id, mac, device_id, now, now))
    db.commit()

    response = {
        "device_id": device_id,
        "status": "provisioned",
        "cert": cert_pem,
        "key": key_pem,
        "ca_cert": CA_CERT.read_text(),
        "mqtt": {
            "host": BROKER_EXTERNAL_HOST,
            "port": BROKER_PORT,
            "topic_image": f"greenhouse/camera/{device_id}/image",
            "topic_status": f"greenhouse/camera/{device_id}/status",
            "topic_config": f"greenhouse/camera/{device_id}/config",
        },
        "capture_interval_s": 10,
    }

    response_topic = f"{TOPIC_RESPONSE_PREFIX}/{device_id}"
    client.publish(response_topic, json.dumps(response), qos=1)
    log.info(f"Provisioned {device_id} — cert and config sent to {response_topic}")


def on_connect(client, userdata, flags, rc, properties=None):
    if rc == 0:
        log.info(f"Connected to broker at {BROKER_HOST}:{BROKER_PORT}")
        client.subscribe(TOPIC_REQUEST, qos=1)
        log.info(f"Listening on {TOPIC_REQUEST}")
    else:
        log.error(f"Connection failed with code {rc}")


def on_message(client, userdata, message):
    db = userdata["db"]
    try:
        payload = json.loads(message.payload.decode())
        log.info(f"Provision request from: {payload.get('device_id', '?')}")
        handle_provision_request(client, db, payload)
    except json.JSONDecodeError:
        log.warning(f"Invalid JSON on {message.topic}")
    except Exception:
        log.exception("Error handling provision request")


def main():
    DEVICES_DIR.mkdir(parents=True, exist_ok=True)
    db = init_db()

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id="provisioning-service",
        userdata={"db": db},
    )
    client.on_connect = on_connect
    client.on_message = on_message

    client.tls_set(
        ca_certs=str(CA_CERT),
        certfile=str(BROKER_CERT),
        keyfile=str(BROKER_KEY),
    )

    client.connect(BROKER_HOST, BROKER_PORT)
    log.info("Provisioning service starting...")
    client.loop_forever()


if __name__ == "__main__":
    main()
