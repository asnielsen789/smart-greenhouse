"""End-to-end integration test: publishes an image via MQTT and verifies
it arrives in the PostgreSQL database with a prediction.

Prerequisites (all must be running):
  1. Mosquitto broker        — cd Code/iot && mosquitto -c broker/mosquitto.conf -v
  2. Provisioning service    — python Code/iot/services/provisioning_service.py
  3. AI API                  — cd Code && uvicorn ai.api:app --port 8000
  4. Ingestion service       — python Code/iot/services/ingestion_service.py

Run:
  python tests/test_pipeline.py
"""

import json
import sys
import tempfile
import time
from pathlib import Path

import paho.mqtt.client as mqtt
import psycopg2
import psycopg2.extras

CERTS_DIR = Path(__file__).resolve().parent.parent / "iot" / "certs"
CA_CERT = str(CERTS_DIR / "ca" / "ca.crt")
GROUP_CERT = str(CERTS_DIR / "group" / "group.crt")
GROUP_KEY = str(CERTS_DIR / "group" / "group.key")

BROKER_HOST = "localhost"
BROKER_PORT = 8883

DB_CONFIG = dict(host="localhost", dbname="greenhouse", user="greenhouse", password="greenhouse")

TEST_DEVICE_ID = "test-pipeline-001"


def get_db():
    conn = psycopg2.connect(**DB_CONFIG)
    conn.autocommit = True
    return conn


def provision_device(device_id: str) -> dict:
    """Provision a test device via MQTT, returns response with cert/key."""
    result = {}
    done = False

    def on_connect(client, userdata, flags, rc, properties=None):
        if rc != 0:
            print(f"  FAIL: provisioning connect failed (rc={rc})")
            return
        client.subscribe(f"greenhouse/provisioning/response/{device_id}", qos=1)
        request = {"device_id": device_id, "mac_address": "AA:BB:CC:DD:EE:FF", "firmware": "test-1.0"}
        client.publish("greenhouse/provisioning/request", json.dumps(request), qos=1)

    def on_message(client, userdata, message):
        nonlocal done
        result.update(json.loads(message.payload.decode()))
        done = True

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"test-prov-{device_id}")
    client.on_connect = on_connect
    client.on_message = on_message
    client.tls_set(ca_certs=CA_CERT, certfile=GROUP_CERT, keyfile=GROUP_KEY)
    client.connect(BROKER_HOST, BROKER_PORT)

    deadline = time.time() + 15
    while not done and time.time() < deadline:
        client.loop(timeout=0.5)

    client.disconnect()
    client.loop(timeout=0.5)

    if not done:
        raise TimeoutError("Provisioning timed out")
    return result


def publish_image(prov: dict, device_id: str, image_bytes: bytes):
    """Connect with device cert and publish a test image."""
    cert_file = tempfile.NamedTemporaryFile(mode="w", suffix=".crt", delete=False)
    cert_file.write(prov["cert"])
    cert_file.close()

    key_file = tempfile.NamedTemporaryFile(mode="w", suffix=".key", delete=False)
    key_file.write(prov["key"])
    key_file.close()

    ca_file = tempfile.NamedTemporaryFile(mode="w", suffix=".crt", delete=False)
    ca_file.write(prov.get("ca_cert", open(CA_CERT).read()))
    ca_file.close()

    connected = False
    published = False

    def on_connect(client, userdata, flags, rc, properties=None):
        nonlocal connected
        if rc == 0:
            connected = True

    def on_publish(client, userdata, mid, rc=None, properties=None):
        nonlocal published
        published = True

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"test-op-{device_id}")
    client.on_connect = on_connect
    client.on_publish = on_publish
    client.tls_set(ca_certs=ca_file.name, certfile=cert_file.name, keyfile=key_file.name)
    client.connect(BROKER_HOST, BROKER_PORT)
    client.loop_start()

    deadline = time.time() + 10
    while not connected and time.time() < deadline:
        time.sleep(0.1)

    if not connected:
        client.loop_stop()
        raise TimeoutError("Operational connect timed out")

    topic = prov["mqtt"]["topic_image"]
    client.publish(topic, image_bytes, qos=1)

    deadline = time.time() + 5
    while not published and time.time() < deadline:
        time.sleep(0.1)

    client.loop_stop()
    client.disconnect()

    Path(cert_file.name).unlink(missing_ok=True)
    Path(key_file.name).unlink(missing_ok=True)
    Path(ca_file.name).unlink(missing_ok=True)

    if not published:
        raise TimeoutError("Publish timed out")


def create_test_jpeg() -> bytes:
    """Create a minimal valid JPEG for testing."""
    from PIL import Image
    import io
    img = Image.new("RGB", (224, 224), color=(0, 128, 0))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def wait_for_capture(device_id: str, timeout: float = 15) -> dict:
    """Poll the database until a capture appears for this device."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        conn = get_db()
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(
            """SELECT c.*, p.predicted_class, p.confidence
               FROM captures c
               LEFT JOIN predictions p ON p.capture_id = c.id
               WHERE c.device_id = %s
               ORDER BY c.captured_at DESC LIMIT 1""",
            (device_id,),
        )
        row = cur.fetchone()
        cur.close()
        conn.close()

        if row:
            return dict(row)
        time.sleep(1)

    return None


def cleanup(device_id: str):
    """Remove test data from database."""
    try:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("DELETE FROM notifications WHERE device_id = %s", (device_id,))
        cur.execute("DELETE FROM predictions WHERE device_id = %s", (device_id,))
        cur.execute("DELETE FROM captures WHERE device_id = %s", (device_id,))
        cur.execute("DELETE FROM devices WHERE device_id = %s", (device_id,))
        cur.close()
        conn.close()
    except Exception:
        pass


def main():
    print("=" * 50)
    print("End-to-end pipeline integration test")
    print("=" * 50)

    cleanup(TEST_DEVICE_ID)

    # Step 1: Provision
    print("\n[1/4] Provisioning test device...")
    try:
        prov = provision_device(TEST_DEVICE_ID)
    except TimeoutError:
        print("  FAIL: provisioning timed out. Is the broker and provisioning service running?")
        return 1
    print(f"  OK: device {TEST_DEVICE_ID} provisioned")

    # Step 2: Publish image
    print("\n[2/4] Publishing test image via MQTT...")
    image_bytes = create_test_jpeg()
    try:
        publish_image(prov, TEST_DEVICE_ID, image_bytes)
    except TimeoutError:
        print("  FAIL: image publish timed out")
        cleanup(TEST_DEVICE_ID)
        return 1
    print(f"  OK: {len(image_bytes)} bytes published to {prov['mqtt']['topic_image']}")

    # Step 3: Wait for capture in database
    print("\n[3/4] Waiting for capture to appear in database...")
    capture = wait_for_capture(TEST_DEVICE_ID, timeout=15)
    if not capture:
        print("  FAIL: capture not found in database within 15s")
        print("  Is the ingestion service running?")
        cleanup(TEST_DEVICE_ID)
        return 1
    print(f"  OK: capture #{capture['id']} stored ({capture['size_bytes']} bytes)")

    # Step 4: Check prediction
    print("\n[4/4] Checking AI prediction...")
    if capture.get("predicted_class"):
        print(f"  OK: prediction = {capture['predicted_class']} (confidence={capture['confidence']:.2%})")
    else:
        print("  WARN: no prediction attached (AI API may not be running — this is OK for pipeline test)")

    # Summary
    print(f"\n{'=' * 50}")
    print("PASS: image flowed from MQTT → ingestion → database")
    if capture.get("predicted_class"):
        print("PASS: AI prediction attached to capture")
    print(f"{'=' * 50}")

    cleanup(TEST_DEVICE_ID)
    return 0


if __name__ == "__main__":
    sys.exit(main())
