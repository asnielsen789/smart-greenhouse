"""Unit tests for the simulated camera's state machine logic."""

import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "iot" / "sim"))

from sim_camera import (
    HEALTHY_CLASS,
    collect_images_by_class,
    generate_sim_device_id,
    next_state,
    pick_image,
)


def test_device_id_is_deterministic():
    id1 = generate_sim_device_id(0)
    id2 = generate_sim_device_id(0)
    assert id1 == id2
    assert id1.startswith("sim-")
    assert len(id1) == 16


def test_device_id_differs_per_index():
    assert generate_sim_device_id(0) != generate_sim_device_id(1)


def test_next_state_healthy_stays_healthy():
    disease_classes = ["Tomato___Late_blight", "Tomato___Early_blight"]
    with patch("sim_camera.random.random", return_value=0.99):
        state = next_state(HEALTHY_CLASS, disease_classes)
    assert state == HEALTHY_CLASS


def test_next_state_healthy_transitions_to_disease():
    disease_classes = ["Tomato___Late_blight", "Tomato___Early_blight"]
    with patch("sim_camera.random.random", return_value=0.01):
        with patch("sim_camera.random.choice", return_value="Tomato___Late_blight"):
            state = next_state(HEALTHY_CLASS, disease_classes)
    assert state == "Tomato___Late_blight"


def test_next_state_diseased_stays_diseased():
    disease_classes = ["Tomato___Late_blight"]
    with patch("sim_camera.random.random", return_value=0.99):
        state = next_state("Tomato___Late_blight", disease_classes)
    assert state == "Tomato___Late_blight"


def test_next_state_diseased_recovers():
    disease_classes = ["Tomato___Late_blight"]
    with patch("sim_camera.random.random", return_value=0.01):
        state = next_state("Tomato___Late_blight", disease_classes)
    assert state == HEALTHY_CLASS


def test_pick_image_returns_from_correct_class(tmp_path):
    healthy_dir = tmp_path / HEALTHY_CLASS
    healthy_dir.mkdir()
    (healthy_dir / "img1.jpg").write_bytes(b"\xff\xd8")
    (healthy_dir / "img2.jpg").write_bytes(b"\xff\xd8")

    disease_dir = tmp_path / "Tomato___Late_blight"
    disease_dir.mkdir()
    (disease_dir / "img3.jpg").write_bytes(b"\xff\xd8")

    by_class = collect_images_by_class(tmp_path)
    img, state = pick_image(by_class, HEALTHY_CLASS)
    assert state == HEALTHY_CLASS
    assert img.parent.name == HEALTHY_CLASS

    img, state = pick_image(by_class, "Tomato___Late_blight")
    assert state == "Tomato___Late_blight"
    assert img.parent.name == "Tomato___Late_blight"


def test_collect_images_by_class(tmp_path):
    for name in [HEALTHY_CLASS, "Tomato___Early_blight"]:
        d = tmp_path / name
        d.mkdir()
        (d / "a.jpg").write_bytes(b"\xff\xd8")
        (d / "b.jpg").write_bytes(b"\xff\xd8")

    (tmp_path / "not_a_tomato").mkdir()
    (tmp_path / "not_a_tomato" / "x.jpg").write_bytes(b"\xff\xd8")

    by_class = collect_images_by_class(tmp_path)
    assert HEALTHY_CLASS in by_class
    assert "Tomato___Early_blight" in by_class
    assert "not_a_tomato" not in by_class
    assert len(by_class[HEALTHY_CLASS]) == 2


def test_state_machine_distribution():
    """Over many transitions, verify healthy→disease and disease→recovery rates are roughly correct."""
    disease_classes = ["Tomato___Late_blight", "Tomato___Early_blight"]
    transitions_from_healthy = 0
    n = 5000

    for _ in range(n):
        s = next_state(HEALTHY_CLASS, disease_classes)
        if s != HEALTHY_CLASS:
            transitions_from_healthy += 1

    onset_rate = transitions_from_healthy / n
    assert 0.02 < onset_rate < 0.10, f"Expected ~5% onset, got {onset_rate:.1%}"

    recoveries = 0
    for _ in range(n):
        s = next_state("Tomato___Late_blight", disease_classes)
        if s == HEALTHY_CLASS:
            recoveries += 1

    recovery_rate = recoveries / n
    assert 0.12 < recovery_rate < 0.30, f"Expected ~20% recovery, got {recovery_rate:.1%}"
