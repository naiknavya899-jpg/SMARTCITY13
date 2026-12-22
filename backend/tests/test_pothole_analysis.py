import io
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from app.services import pothole_analysis
from app.services.pothole_analysis import ModelUnavailable, analyze_image, classify_measurement


def valid_png():
    output = io.BytesIO()
    Image.new("RGB", (48, 48), "gray").save(output, format="PNG")
    return output.getvalue()


class PotholeAnalysisTests(unittest.TestCase):
    def test_rejects_invalid_image_bytes(self):
        with self.assertRaisesRegex(ValueError, "not a valid image"):
            analyze_image(b"invalid", "image/png", "road.png", None, None, None, None)

    def test_pixel_and_calibrated_severity_use_distinct_bases(self):
        self.assertEqual(classify_measurement(100)[1:], ("Low", "pixel_area_px2"))
        self.assertEqual(classify_measurement(5000)[1:], ("Medium", "pixel_area_px2"))
        self.assertEqual(classify_measurement(20000)[1:], ("High", "pixel_area_px2"))
        self.assertEqual(classify_measurement(100, 600)[1:], ("High", "calibrated_area_cm2"))

    def test_missing_weights_returns_configuration_error_without_fake_results(self):
        with patch("app.services.pothole_analysis.POTHOLE_MODEL_PATH", ""):
            pothole_analysis.initialize_model()
            with self.assertRaisesRegex(ModelUnavailable, "not configured"):
                analyze_image(valid_png(), "image/png", "road.png", None, None, None, None)

    def test_model_inference_failure_is_reported(self):
        class FailedModel:
            task = "detect"
            names = {0: "pothole"}
            def __init__(self, _weights):
                pass
            def predict(self, *_args, **_kwargs):
                raise RuntimeError("model inference failed")

        fake_cv2 = SimpleNamespace()
        fake_ultralytics = SimpleNamespace(YOLO=FailedModel)
        with patch("app.services.pothole_analysis.POTHOLE_MODEL_PATH", "configured.pt"), \
             patch("pathlib.Path.is_file", return_value=True), \
             patch.dict(sys.modules, {"cv2": fake_cv2, "ultralytics": fake_ultralytics}):
            pothole_analysis.initialize_model()
            with self.assertRaisesRegex(ModelUnavailable, "inference failed"):
                analyze_image(valid_png(), "image/png", "road.png", None, None, None, None)

    def test_model_status_hides_weights_path_and_requires_pothole_class(self):
        class GenericModel:
            task = "detect"
            names = {0: "person", 1: "car"}
            def __init__(self, _weights):
                pass

        with patch("app.services.pothole_analysis.POTHOLE_MODEL_PATH", "model.pt"), \
             patch("pathlib.Path.is_file", return_value=True), \
             patch.dict(sys.modules, {"ultralytics": SimpleNamespace(YOLO=GenericModel)}):
            pothole_analysis.initialize_model()
            status = pothole_analysis.model_status()
        self.assertFalse(status["loaded"])
        self.assertIn("pothole class", status["error"])
        self.assertNotIn("path", " ".join(status))

    def test_missing_and_invalid_model_files_are_reported_without_paths(self):
        with patch("app.services.pothole_analysis.POTHOLE_MODEL_PATH", "missing.pt"), \
             patch("pathlib.Path.is_file", return_value=False):
            pothole_analysis.initialize_model()
            missing = pothole_analysis.model_status()
        self.assertTrue(missing["configured"])
        self.assertFalse(missing["exists"])
        self.assertFalse(missing["loaded"])
        self.assertIn("does not exist", missing["error"])

        class BrokenWeights:
            def __init__(self, _weights):
                raise RuntimeError("bad checkpoint at C:/private/path.pt")

        with patch("app.services.pothole_analysis.POTHOLE_MODEL_PATH", "broken.pt"), \
             patch("pathlib.Path.is_file", return_value=True), \
             patch.dict(sys.modules, {"ultralytics": SimpleNamespace(YOLO=BrokenWeights)}):
            pothole_analysis.initialize_model()
            invalid = pothole_analysis.model_status()
        self.assertFalse(invalid["loaded"])
        self.assertNotIn("private", invalid["error"])

    def test_detection_and_segmentation_model_status(self):
        for task in ("detect", "segment"):
            class TrainedModel:
                names = {0: "pothole"}
                def __init__(self, _weights):
                    self.task = task

            with self.subTest(task=task), \
                 patch("app.services.pothole_analysis.POTHOLE_MODEL_PATH", "model.pt"), \
                 patch("pathlib.Path.is_file", return_value=True), \
                 patch.dict(sys.modules, {"ultralytics": SimpleNamespace(YOLO=TrainedModel)}):
                pothole_analysis.initialize_model()
                status = pothole_analysis.model_status()
                self.assertTrue(status["loaded"])
                self.assertEqual(status["task"], task)
                self.assertEqual(status["class_names"], ["pothole"])


if __name__ == "__main__":
    unittest.main()
