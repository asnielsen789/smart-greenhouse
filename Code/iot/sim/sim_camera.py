"""
Simulated ESP32-CAM: provisions via MQTT like the real firmware,
then publishes PlantVillage dataset images at the configured interval.

Uses a state machine to simulate realistic plant health progression:
  healthy (95%) ──► disease onset (5%) ──► stays diseased (80%) ──► recovery (20%)
"""

import json
import logging
import random
import tempfile
import time
import uuid
from pathlib import Path

import paho.mqtt.client as mqtt

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("sim-camera")

# ── Configuration ────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent

BROKER_HOST = "localhost"
BROKER_PORT = 8883
CAPTURE_INTERVAL_S = 10

DATASET_DIR = BASE_DIR.parent / "data" / "PlantVillage"
HEALTHY_CLASS = "Tomato___healthy"

P_DISEASE_ONSET = 0.05      # chance per frame of going from healthy → disease
P_RECOVERY = 0.20           # chance per frame of going from disease → healthy

# ── Certificates ─────────────────────────────────────────────────────
CERTS_DIR = BASE_DIR / "certs"
CA_CERT = CERTS_DIR / "ca" / "ca.crt"
GROUP_CERT = CERTS_DIR / "group" / "group.crt"
GROUP_KEY = CERTS_DIR / "group" / "group.key"


def generate_sim_device_id(index: int) -> str:
    seed = uuid.uuid5(uuid.NAMESPACE_DNS, f"sim-camera-{index}")
    mac_bytes = seed.bytes[:6]
    mac_hex = "".join(f"{b:02x}" for b in mac_bytes)
    return f"sim-{mac_hex}"


def collect_images_by_class(dataset_dir: Path) -> dict[str, list[Path]]:
    by_class: dict[str, list[Path]] = {}
    for class_dir in sorted(dataset_dir.iterdir()):
        if class_dir.is_dir() and class_dir.name.startswith("Tomato___"):
            imgs = [f for f in class_dir.iterdir() if f.suffix.lower() in (".jpg", ".jpeg", ".png")]
            if imgs:
                by_class[class_dir.name] = imgs
    if not by_class:
        raise FileNotFoundError(f"No images found in {dataset_dir}")
    total = sum(len(v) for v in by_class.values())
    log.info("Loaded %d images across %d classes", total, len(by_class))
    return by_class


def pick_image(by_class: dict[str, list[Path]], state: str) -> tuple[Path, str]:
    img = random.choice(by_class[state])
    return img, state


def next_state(current: str, disease_classes: list[str]) -> str:
    if current == HEALTHY_CLASS:
        if random.random() < P_DISEASE_ONSET:
            new = random.choice(disease_classes)
            log.info("State: healthy → %s", new.replace("Tomato___", ""))
            return new
        return current
    else:
        if random.random() < P_RECOVERY:
            log.info("State: %s → healthy", current.replace("Tomato___", ""))
            return HEALTHY_CLASS
        return current


def provision(device_id: str) -> dict:
    result = {}
    done = False

    def on_connect(client, userdata, flags, rc, properties=None):
        if rc != 0:
            log.error("Provisioning connect failed: rc=%d", rc)
            return
        log.info("[%s] Connected for provisioning", device_id)
        response_topic = f"greenhouse/provisioning/response/{device_id}"
        client.subscribe(response_topic, qos=1)
        request = {"device_id": device_id, "mac_address": device_id.replace("sim-", ""), "firmware": "sim-1.0"}
        client.publish("greenhouse/provisioning/request", json.dumps(request), qos=1)
        log.info("[%s] Provisioning request sent", device_id)

    def on_message(client, userdata, message):
        nonlocal done
        try:
            payload = json.loads(message.payload.decode())
            result.update(payload)
            done = True
            log.info("[%s] Provisioning response received", device_id)
        except json.JSONDecodeError:
            log.error("[%s] Invalid provisioning response", device_id)

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"sim-prov-{device_id}",
    )
    client.on_connect = on_connect
    client.on_message = on_message
    client.tls_set(ca_certs=str(CA_CERT), certfile=str(GROUP_CERT), keyfile=str(GROUP_KEY))
    client.connect(BROKER_HOST, BROKER_PORT)

    deadline = time.time() + 15
    while not done and time.time() < deadline:
        client.loop(timeout=0.5)

    client.disconnect()
    client.loop(timeout=0.5)

    if not done:
        raise TimeoutError(f"Provisioning timed out for {device_id}")

    return result


def run_camera(device_id: str, prov: dict, by_class: dict[str, list[Path]], interval: int):
    cert_pem = prov["cert"]
    key_pem = prov["key"]
    ca_pem = prov.get("ca_cert", CA_CERT.read_text())

    cert_file = tempfile.NamedTemporaryFile(mode="w", suffix=".crt", delete=False)
    cert_file.write(cert_pem)
    cert_file.close()

    key_file = tempfile.NamedTemporaryFile(mode="w", suffix=".key", delete=False)
    key_file.write(key_pem)
    key_file.close()

    ca_file = tempfile.NamedTemporaryFile(mode="w", suffix=".crt", delete=False)
    ca_file.write(ca_pem)
    ca_file.close()

    topic_image = prov["mqtt"]["topic_image"]
    topic_status = prov["mqtt"]["topic_status"]
    capture_interval = prov.get("capture_interval_s", interval)

    connected = False

    def on_connect(client, userdata, flags, rc, properties=None):
        nonlocal connected
        if rc != 0:
            log.error("[%s] Operational connect failed: rc=%d", device_id, rc)
            return
        connected = True
        log.info("[%s] Operational — publishing to %s every %ds", device_id, topic_image, capture_interval)
        status = {"device_id": device_id, "status": "online", "firmware": "sim-1.0"}
        client.publish(topic_status, json.dumps(status), qos=1)

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"sim-op-{device_id}",
    )
    client.on_connect = on_connect
    client.tls_set(ca_certs=ca_file.name, certfile=cert_file.name, keyfile=key_file.name)
    client.connect(BROKER_HOST, BROKER_PORT)
    client.loop_start()

    deadline = time.time() + 10
    while not connected and time.time() < deadline:
        time.sleep(0.1)

    if not connected:
        client.loop_stop()
        raise TimeoutError(f"Operational connection timed out for {device_id}")

    disease_classes = [c for c in by_class if c != HEALTHY_CLASS]
    state = HEALTHY_CLASS
    count = 0

    try:
        while True:
            img, state = pick_image(by_class, state)
            data = img.read_bytes()
            client.publish(topic_image, data, qos=1)
            count += 1

            class_label = state.replace("Tomato___", "").replace("_", " ")
            log.info("[%s] #%d sent %s (%d bytes) [%s]", device_id, count, img.name, len(data), class_label)

            state = next_state(state, disease_classes)

            time.sleep(capture_interval)
    except KeyboardInterrupt:
        log.info("[%s] Stopped after %d images", device_id, count)
    finally:
        status = {"device_id": device_id, "status": "offline", "firmware": "sim-1.0"}
        client.publish(topic_status, json.dumps(status), qos=1)
        time.sleep(0.5)
        client.loop_stop()
        client.disconnect()

        Path(cert_file.name).unlink(missing_ok=True)
        Path(key_file.name).unlink(missing_ok=True)
        Path(ca_file.name).unlink(missing_ok=True)


def main():
    by_class = collect_images_by_class(DATASET_DIR)

    if HEALTHY_CLASS not in by_class:
        log.error("Dataset must contain a '%s' directory", HEALTHY_CLASS)
        return

    disease_classes = [c for c in by_class if c != HEALTHY_CLASS]
    log.info("Healthy images: %d | Disease classes: %s",
             len(by_class[HEALTHY_CLASS]),
             ", ".join(c.replace("Tomato___", "") for c in disease_classes))
    log.info("Transition probabilities: onset=%.0f%%, recovery=%.0f%%",
             P_DISEASE_ONSET * 100, P_RECOVERY * 100)

    device_id = generate_sim_device_id(0)
    log.info("Device ID: %s", device_id)

    log.info("Provisioning...")
    prov = provision(device_id)

    log.info("Starting operational loop (interval=%ds)...", CAPTURE_INTERVAL_S)
    run_camera(device_id, prov, by_class, CAPTURE_INTERVAL_S)


if __name__ == "__main__":
    main()
