from ai.config import DISPLAY_NAMES
from ai.predict import predict_image


def test_predict_returns_required_fields(trained_models, sample_image_path):
    binary_model, disease_model, disease_names = trained_models
    result = predict_image(sample_image_path, binary_model, disease_model, disease_names)
    assert "prediction" in result
    assert "confidence" in result
    assert "top_3" in result
    assert "inference_time_ms" in result
    assert "alert_level" in result


def test_predict_confidence_is_valid(trained_models, sample_image_path):
    binary_model, disease_model, disease_names = trained_models
    result = predict_image(sample_image_path, binary_model, disease_model, disease_names)
    assert 0.0 <= result["confidence"] <= 1.0


def test_predict_top3_is_not_empty(trained_models, sample_image_path):
    binary_model, disease_model, disease_names = trained_models
    result = predict_image(sample_image_path, binary_model, disease_model, disease_names)
    assert len(result["top_3"]) >= 1
    for entry in result["top_3"]:
        assert "class" in entry
        assert "confidence" in entry


def test_predict_top3_is_sorted_descending(trained_models, sample_image_path):
    binary_model, disease_model, disease_names = trained_models
    result = predict_image(sample_image_path, binary_model, disease_model, disease_names)
    confidences = [entry["confidence"] for entry in result["top_3"]]
    assert confidences == sorted(confidences, reverse=True)


def test_predict_class_name_is_known(trained_models, sample_image_path):
    binary_model, disease_model, disease_names = trained_models
    result = predict_image(sample_image_path, binary_model, disease_model, disease_names)
    assert result["prediction"] in DISPLAY_NAMES.values()


def test_predict_from_bytes(trained_models, sample_image_bytes):
    binary_model, disease_model, disease_names = trained_models
    result = predict_image(sample_image_bytes, binary_model, disease_model, disease_names)
    assert "prediction" in result
    assert 0.0 <= result["confidence"] <= 1.0


def test_alert_level_is_valid(trained_models, sample_image_path):
    binary_model, disease_model, disease_names = trained_models
    result = predict_image(sample_image_path, binary_model, disease_model, disease_names)
    assert result["alert_level"] in {"auto_alert", "manual_verify", "log_only"}


def test_predict_inference_time_is_positive(trained_models, sample_image_path):
    binary_model, disease_model, disease_names = trained_models
    result = predict_image(sample_image_path, binary_model, disease_model, disease_names)
    assert result["inference_time_ms"] > 0
