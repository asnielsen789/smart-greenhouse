"""End-to-end test: simulates a camera requesting provisioning.

Prerequisites: broker and provisioning_service must be running.
  1. powershell services\\start_broker.ps1
  2. python services\\provisioning_service.py
  3. python tests\\test_provisioning.py

Can also be run via pytest (skips automatically if broker is unreachable).
"""

import json
import socket
import ssl
import time
import uuid
from pathlib import Path

import paho.mqtt.client as mqtt
import pytest

CERTS_DIR = Path(__file__).resolve().parent.parent / "iot" / "certs"
CA_CERT = str(CERTS_DIR / "ca" / "ca.crt")
GROUP_CERT = str(CERTS_DIR / "group" / "group.crt")
GROUP_KEY = str(CERTS_DIR / "group" / "group.key")

BROKER_HOST = "localhost"
BROKER_PORT = 8883


def _broker_reachable():
    try:
        s = socket.create_connection((BROKER_HOST, BROKER_PORT), timeout=2)
        s.close()
        return True
    except OSError:
        return False


@pytest.mark.skipif(not _broker_reachable(), reason="MQTT broker not running")
def test_provisioning_flow():
    device_id = f"cam-{uuid.uuid4().hex[:8]}"
    response_topic = f"greenhouse/provisioning/response/{device_id}"
    result = {}

    def on_connect(client, userdata, flags, rc, properties=None):
        if rc != 0:
            pytest.fail(f"connection refused (rc={rc})")
            return
        client.subscribe(response_topic, qos=1)
        request = {
            "device_id": device_id,
            "mac_address": "AA:BB:CC:DD:EE:FF",
        }
        client.publish("greenhouse/provisioning/request", json.dumps(request), qos=1)

    def on_message(client, userdata, message):
        result.update(json.loads(message.payload.decode()))
        client.disconnect()

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=device_id,
    )
    client.on_connect = on_connect
    client.on_message = on_message
    client.tls_set(ca_certs=CA_CERT, certfile=GROUP_CERT, keyfile=GROUP_KEY)
    client.connect(BROKER_HOST, BROKER_PORT)

    client.loop_start()
    deadline = time.time() + 10
    while not result and time.time() < deadline:
        time.sleep(0.1)
    client.loop_stop()

    assert result, "No response received within 10s — is the provisioning service running?"
    assert result["status"] == "ok"
    assert result.get("cert")
    assert result.get("key")
    assert result.get("ca_cert")
    assert result.get("mqtt")
    assert result.get("capture_interval_s")


if __name__ == "__main__":
    if not _broker_reachable():
        print("FAIL: broker not reachable")
        raise SystemExit(1)

    test_provisioning_flow()
    print(f"\nPASS: provisioning flow complete")
