import io

import pytest
from fastapi.testclient import TestClient

from ai.api import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health_endpoint(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "binary_model_loaded" in data
    assert "disease_model_loaded" in data


def test_predict_endpoint_with_image(client, sample_image_bytes):
    response = client.post(
        "/api/predict",
        files={"file": ("leaf.jpg", io.BytesIO(sample_image_bytes), "image/jpeg")},
    )
    assert response.status_code == 200
    data = response.json()
    assert "prediction" in data
    assert "confidence" in data
    assert "top_3" in data
    assert "inference_time_ms" in data
    assert "alert_level" in data


def test_predict_endpoint_without_file(client):
    response = client.post("/api/predict")
    assert response.status_code == 422


def test_predict_endpoint_with_non_image(client):
    response = client.post(
        "/api/predict",
        files={"file": ("notes.txt", io.BytesIO(b"not an image"), "text/plain")},
    )
    assert response.status_code == 400
