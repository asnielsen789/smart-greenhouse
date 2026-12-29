# Smart Greenhouse — IoT + AI Prototype

---

## Table of Contents

1. [Project Description](#1-project-description)
2. [System Architecture](#2-system-architecture)
3. [Project Structure](#3-project-structure)
4. [Running the System](#4-running-the-system)
5. [Developer Reference](#5-developer-reference)

---

## 1. Project Description

A smart greenhouse prototype where a network of cameras monitors tomato plants
for disease. Cameras auto-provision onto the network (zero-touch), capture images
at fixed intervals, and send them to a central server that runs an AI model
to classify whether a leaf is healthy or diseased.

The system consists of four integrated parts:

**IoT Camera Network** — ESP32-S3 cameras (simulated in the prototype with Python)
that auto-provision via MQTT using shared group certificates. Each camera receives
a unique X.509 device certificate at first boot, then starts its capture loop.
The provisioning flow mirrors AWS IoT Core's "provisioning by claim" pattern.

**Two-Stage AI Pipeline** — Image classification using two MobileNetV3-Small models
(~2.5M parameters each, lighter than a single EfficientNet-B0):
- **Stage 1 (Binary):** Healthy vs Diseased — gives a clear signal for alert thresholds
- **Stage 2 (Disease):** 9 disease classes — only runs when stage 1 flags disease

The two-stage design solves a real problem: a single 10-class model spreads
probability across similar diseases, so no class breaks the alert threshold even
when the model is confident the plant is sick. The binary stage provides an
unambiguous healthy/diseased signal.

**Web Dashboard** — Real-time overview of all cameras, disease notifications with
confirm/false-positive feedback, and per-camera image timelines with first-detection
markers.

**Data Persistence** — PostgreSQL stores classification results, device registry,
and notifications. Images are stored on disk with filenames matching database IDs.

### Dataset

PlantVillage Tomato Leaf Dataset (~18,000 images, 10 classes).
Source: https://www.kaggle.com/datasets/charuchaudhry/plantvillage-tomato-leaf-dataset

The dataset is **not included** in the repo (220 MB). To download:
```powershell
cd "Smart Greenhouse\Code"
python -m ai.download_dataset
```

### Simulated Camera

Since the prototype has no live tomato plants to photograph, a simulated camera
feeds real PlantVillage dataset images through the same provisioning and MQTT
pipeline as a physical ESP32-CAM would. A state machine models realistic plant
health progression:

- Healthy plant: 95% chance of staying healthy, 5% chance of disease onset
- Diseased plant: 80% chance of staying diseased, 20% chance of recovery

---

## 2. System Architecture

```
                              ┌──────────────┐
┌──────────────┐   MQTT/TLS   │  Mosquitto   │    MQTT/TLS  ┌──────────────┐
│  ESP32-CAM   │─────────────►│   Broker     │◄─────────────│ Provisioning │
│  (or sim)    │   port 8883  │  (port 8883) │              │  Service     │
└──────┬───────┘              └──────┬───────┘              └──────────────┘
       │                             │
       │ group cert                  │ subscribe greenhouse/cameras/#
       │ at first boot               │
       ▼                             ▼
┌──────────────┐              ┌─────────────┐   HTTP POST   ┌──────────────┐
│ Provisioned  │              │  Ingestion  │──────────────►│   AI API     │
│ with unique  │              │  Service    │  /api/predict │  (FastAPI)   │
│ device cert  │              └──────┬──────┘               └──────────────┘
└──────────────┘                     │                        Binary model
                                     │ store image            + Disease model
                                     │ + prediction
                                     ▼
                              ┌──────────────┐
                              │ PostgreSQL   │◄─────────────┌──────────────┐
                              │ + file store │              │  Dashboard   │
                              └──────────────┘              │  (Flask:5000)│
                                                            └──────────────┘
```

### Communication Flow

1. Camera boots with shared group certificate, connects to broker over TLS
2. Provisioning service issues a unique per-device X.509 certificate
3. Camera reconnects with its own cert, starts publishing JPEG images
4. Ingestion service receives images, saves to disk, calls AI API
5. AI API runs two-stage classification, returns prediction + confidence
6. Ingestion stores results in PostgreSQL, creates notification if confidence >= 85%
7. Dashboard displays cameras, predictions, and notifications in real time

### Security (3-Level Certificate Hierarchy)

1. **Root CA** — self-signed (prototype), signs all other certs
2. **Group certificate** — shared claim cert baked into all firmware, used only for provisioning
3. **Per-device certificate** — generated at runtime, used for all operational communication

All MQTT communication is encrypted via TLS. ACL rules restrict group cert to
provisioning topics only; device certs get access to their own subtopics.

---

## 3. Project Structure

```
Smart Greenhouse/
│
├── README.md                   ← you are here
│
└── Code/
    ├── ai/                     — AI pipeline (training, evaluation, prediction, API)
    │   ├── config.py           — Class names, paths, hyperparameters, thresholds
    │   ├── dataset.py          — Data loading, binary/disease splits, class weights
    │   ├── model.py            — MobileNetV3-Small builder with freeze/unfreeze
    │   ├── train.py            — Trains both stages sequentially
    │   ├── evaluate.py         — Confusion matrices, classification reports
    │   ├── predict.py          — Two-stage inference logic
    │   ├── api.py              — FastAPI REST endpoint (POST /api/predict)
    │   └── download_dataset.py — Downloads PlantVillage via kagglehub
    │
    ├── iot/
    │   ├── broker/             — Mosquitto config (TLS on 8883, ACL rules)
    │   ├── certs/              — PKI: CA, group cert, broker cert, device certs
    │   ├── firmware/           — ESP32-CAM C++ firmware (PlatformIO)
    │   ├── services/           — Provisioning, ingestion, database setup
    │   ├── sim/                — Simulated camera with state machine
    │   └── images/             — Captured images (runtime, organized by device)
    │
    ├── web/
    │   └── web_dashboard.py    — Flask dashboard with AJAX polling
    │
    ├── tests/                  — 6 test files, 25+ tests
    │   ├── test_predict.py     — 8 tests on two-stage prediction pipeline
    │   ├── test_api.py         — 4 tests on FastAPI endpoint
    │   ├── test_dataset.py     — 4 tests on transforms and class weights
    │   ├── test_sim_camera.py  — 9 tests on camera state machine
    │   ├── test_provisioning.py— Provisioning flow (skips if broker offline)
    │   └── test_pipeline.py    — End-to-end: MQTT → ingestion → DB → prediction
    │
    ├── models/                 — Trained checkpoints (binary_model.pth, disease_model.pth)
    ├── outputs/                — Confusion matrices, reports, training curves
    ├── start_all.ps1           — Launch all services (one command)
    ├── stop_all.ps1            — Stop all services
    └── requirements.txt
```

---

## 4. Running the System

### Dependencies

The following must be installed before running:

| Dependency | Install | Purpose |
|---|---|---|
| **Python 3.12+** | python.org | All services and AI |
| **Mosquitto** | `winget install EclipseFoundation.Mosquitto` | MQTT broker |
| **PostgreSQL 18** | postgresql.org (local install with pgAdmin) | Data persistence |

Python packages are installed with:
```powershell
cd "Smart Greenhouse\Code"
pip install -r requirements.txt
```

Trained model checkpoints and TLS certificates are **not in the repo**. Train the models
and generate the certificates first, as described in [First-time setup](#first-time-setup).

### Starting everything

From the `Code/` directory:

```powershell
powershell -ExecutionPolicy Bypass -File .\start_all.ps1 -Camera
```

This single command:
1. Checks that Mosquitto, Python, and PostgreSQL are available
2. Launches the MQTT broker, AI API, provisioning, ingestion, and dashboard in separate windows
3. Waits for each service to be ready before starting the next
4. Starts the simulated camera (with `-Camera` flag)
5. Prints URLs for the dashboard and API
6. **Press any key to gracefully shut down all services**

Available flags:

| Flag | Effect |
|---|---|
| `-Camera` | Also start the simulated camera |
| `-DbSetup` | Run one-time database setup before starting |
| `-Camera -DbSetup` | Both: first-time full launch |

First time running? Use `-Camera -DbSetup` to create the database tables.

### Stopping

Press any key in the launcher window, or from a separate terminal:
```powershell
powershell -ExecutionPolicy Bypass -File .\stop_all.ps1
```

### What to expect

After starting with `-Camera`:
- Open **http://localhost:5000** in a browser
- The simulated camera provisions itself and starts sending images every 10 seconds
- The dashboard shows the camera appearing, images arriving, and predictions updating
- When a diseased leaf is detected with >= 85% confidence, a notification appears
- Click "Notifications" in the nav bar to confirm or mark as false positive

---

## 5. Developer Reference

The sections below cover first-time setup, manual service startup, reset
procedures, configuration, and troubleshooting. These are primarily useful
for development, not for evaluating the prototype.

### Running tests

```powershell
cd "Smart Greenhouse\Code"
python -m pytest tests/ -v
```

This runs the unit tests (predict, API, dataset, sim camera) without needing
any services running. The provisioning test auto-skips if the broker is offline.

The end-to-end pipeline test (`test_pipeline.py`) is a standalone script that
requires all services to be running:
```powershell
python tests/test_pipeline.py
```

### First-time setup

#### Generate certificates (not in the repo)

```powershell
powershell "Smart Greenhouse\Code\iot\certs\generate_pki.ps1"
```

#### Set up the database

```powershell
python "Smart Greenhouse\Code\iot\services\db_setup.py"
```

Or use `.\start_all.ps1 -DbSetup` which runs this automatically.

#### Train the AI model (checkpoints are not in the repo)

```powershell
cd "Smart Greenhouse\Code"
python -m ai.download_dataset
python -m ai.train
python -m ai.evaluate
```

#### Open firewall port (run as Administrator, one-time)

```powershell
New-NetFirewallRule -DisplayName "Mosquitto MQTT TLS" -Direction Inbound -LocalPort 8883 -Protocol TCP -Action Allow
```

#### Configure WiFi hotspot (only for real ESP32 hardware)

- Settings > Network & Internet > Mobile hotspot
- Copy `Code/iot/firmware/src/config.example.h` to `config.h` in the same folder and fill in your WiFi details
- SSID: `GH-NET` (must match `config.h`)
- Band: **2.4 GHz** (ESP32 doesn't support 5/6 GHz)

#### Flash ESP32-CAM firmware (optional — real hardware only)

```powershell
platformio run -t upload -d "Smart Greenhouse\Code\iot\firmware"
```

### Running manually (individual terminals)

Start these in **five separate terminals**, in order:

**Terminal 1 — MQTT Broker**
```powershell
cd "Smart Greenhouse\Code\iot"
& "C:\Program Files\mosquitto\mosquitto" -c "broker\mosquitto.conf" -v
```

**Terminal 2 — Provisioning Service**
```powershell
python "Smart Greenhouse\Code\iot\services\provisioning_service.py"
```

**Terminal 3 — AI Prediction API**
```powershell
cd "Smart Greenhouse\Code"
uvicorn ai.api:app --port 8000
```

**Terminal 4 — Ingestion Service**
```powershell
python "Smart Greenhouse\Code\iot\services\ingestion_service.py"
```

**Terminal 5 — Web Dashboard**
```powershell
python "Smart Greenhouse\Code\web\web_dashboard.py"
```

Then open **http://localhost:5000** in a browser.

**Terminal 6 (optional) — Simulated Camera**
```powershell
python "Smart Greenhouse\Code\iot\sim\sim_camera.py"
```

### Reset procedures

#### Flush all data (database + images)

```powershell
python -c "import psycopg2; from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT; conn = psycopg2.connect(host='localhost', user='postgres', password='postgres'); conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT); conn.cursor().execute('DROP DATABASE IF EXISTS greenhouse'); conn.close(); print('Database dropped')"
python "Smart Greenhouse\Code\iot\services\db_setup.py"

Remove-Item "Smart Greenhouse\Code\iot\images\*" -Recurse -Force
Remove-Item "Smart Greenhouse\Code\iot\services\devices.db" -Force -ErrorAction SilentlyContinue
```

#### Flush images only (keep device registrations)

```powershell
python -c "import psycopg2; conn = psycopg2.connect(host='localhost', dbname='greenhouse', user='greenhouse', password='greenhouse'); cur = conn.cursor(); cur.execute('DELETE FROM notifications'); cur.execute('DELETE FROM predictions'); cur.execute('DELETE FROM captures'); conn.commit(); print('Tables cleared')"
Remove-Item "Smart Greenhouse\Code\iot\images\*" -Recurse -Force
```

#### Re-provision all devices

```powershell
Remove-Item "Smart Greenhouse\Code\iot\certs\devices\*" -Force -ErrorAction SilentlyContinue
Remove-Item "Smart Greenhouse\Code\iot\services\devices.db" -Force -ErrorAction SilentlyContinue
python -c "import psycopg2; conn = psycopg2.connect(host='localhost', dbname='greenhouse', user='greenhouse', password='greenhouse'); conn.cursor().execute('DELETE FROM devices'); conn.commit(); print('Devices cleared')"
```

#### Regenerate all certificates

```powershell
Remove-Item "Smart Greenhouse\Code\iot\certs\ca", "Smart Greenhouse\Code\iot\certs\broker", "Smart Greenhouse\Code\iot\certs\group", "Smart Greenhouse\Code\iot\certs\devices" -Recurse -Force
powershell "Smart Greenhouse\Code\iot\certs\generate_pki.ps1"
```

### Configuration reference

| Setting | File | Default |
|---|---|---|
| WiFi SSID/password | `iot/firmware/src/config.h` | GH-NET / your own password |
| Broker host (ESP32) | `iot/firmware/src/config.h` | 192.168.137.1 |
| Broker TLS port | `iot/broker/mosquitto.conf` | 8883 |
| Broker debug port | `iot/broker/mosquitto.conf` | 1884 (localhost only) |
| Capture interval | `iot/firmware/src/config.h` + `iot/services/provisioning_service.py` | 10s |
| Sim disease onset | `iot/sim/sim_camera.py` | 5% per frame |
| Sim recovery rate | `iot/sim/sim_camera.py` | 20% per frame |
| PostgreSQL credentials | `iot/services/db_setup.py` + `iot/services/*.py` | greenhouse/greenhouse |
| AI API endpoint | `iot/services/ingestion_service.py` | http://localhost:8000/api/predict |
| AI confidence alert | `ai/config.py` | >= 0.85 |
| Dashboard port | `web/web_dashboard.py` | 5000 |

### Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| ESP32 can't find WiFi | Hotspot off or on 5GHz | Enable hotspot, set to 2.4 GHz |
| TLS connection timeout | Firewall blocking 8883 | Add inbound firewall rule |
| TLS cert verify failed | mbedTLS IP SAN issue | `skip_cert_common_name_check` is set in firmware |
| Broker port conflict | Default Mosquitto service on 1883 | Our broker uses 8883/1884 |
| Stale camera images | Framebuffer not flushed | Firmware discards one frame before capture |
| `psycopg2` not found | Wrong Python environment | `pip install -r requirements.txt` |
| AI API not available | Ingestion logs warning, skips prediction | Start uvicorn before ingestion service |
| Execution policy error | PowerShell blocks unsigned scripts | `powershell -ExecutionPolicy Bypass -File .\start_all.ps1` |
