from pathlib import Path
from unittest.mock import Mock, call

import pytest

from counter.domain.actions import CountDetectedObjects, FindDetectedObjects
from counter.domain.models import Box, ObjectCount, Prediction
from counter.domain.ports import DebugImageWriter, ObjectDetector
from tests.domain.helpers import generate_prediction


class TestFindDetectedObjects:
    @pytest.fixture
    def object_detector(self) -> Mock:
        object_detector = Mock(spec=ObjectDetector)
        object_detector.predict.return_value = [
            Prediction('cat', 0.9, Box(0.1, 0.2, 0.3, 0.4)),
            Prediction('dog', 0.4, Box(0.5, 0.6, 0.7, 0.8)),
            Prediction('cat', 0.5, Box(0.2, 0.3, 0.4, 0.5)),
        ]
        return object_detector

    def test_returns_predictions_at_or_above_threshold_unchanged(self, object_detector):
        predictions = FindDetectedObjects(object_detector).execute(None, 0.5)

        assert predictions == [Prediction('cat', 0.9, Box(0.1, 0.2, 0.3, 0.4)),
                               Prediction('cat', 0.5, Box(0.2, 0.3, 0.4, 0.5))]

    def test_returns_empty_list_when_nothing_passes(self, object_detector):
        assert FindDetectedObjects(object_detector).execute(None, 0.95) == []

    def test_sends_image_to_detector(self, object_detector):
        with open(Path(__file__).parents[2] / "resources" / "images" / "cat.jpg", "rb") as image:
            FindDetectedObjects(object_detector).execute(image, 0.5)

        object_detector.predict.assert_called_once_with(image)

    def test_debug_mode_saves_all_and_kept_predictions(self, object_detector):
        debug_image_writer = Mock(spec=DebugImageWriter)
        image = object()

        FindDetectedObjects(object_detector, debug_image_writer).execute(image, 0.5)

        all_predictions = object_detector.predict.return_value
        kept = [all_predictions[0], all_predictions[2]]
        assert debug_image_writer.write.call_args_list == [
            call(image, all_predictions, "all_predictions.jpg"),
            call(image, kept, "valid_predictions_with_threshold_0.5.jpg"),
        ]

    def test_debug_mode_is_off_without_a_writer(self, object_detector, monkeypatch):
        """No writer means nothing is drawn: the use case no longer reaches for Pillow or debug.py."""
        import counter.debug
        drawn = []
        monkeypatch.setattr(counter.debug, "draw", lambda *args: drawn.append(args))

        FindDetectedObjects(object_detector).execute(None, 0.5)

        assert drawn == []


class TestCountDetectedObjects:
    @pytest.fixture
    def object_detector(self) -> Mock:
        object_detector = Mock()
        object_detector.predict.return_value = [generate_prediction('cat', 0.9),
                                                generate_prediction('cat', 0.8),
                                                generate_prediction('dog', 0.8),
                                                generate_prediction('dog', 0.1),
                                                generate_prediction('rabbit', 0.9)]
        return object_detector

    @pytest.fixture
    def count_object_repo(self) -> Mock:
        return Mock()

    def test_count_valid_predictions(self, object_detector, count_object_repo) -> None:
        response = CountDetectedObjects(object_detector, count_object_repo).execute(None, 0.5)
        assert sorted(response.current_objects, key=lambda x: x.object_class) == \
            [ObjectCount('cat', 2), ObjectCount('dog', 1), ObjectCount('rabbit', 1)]

    def test_passes_debug_image_writer_to_detection(self, object_detector, count_object_repo):
        debug_image_writer = Mock(spec=DebugImageWriter)

        CountDetectedObjects(object_detector, count_object_repo, debug_image_writer).execute(None, 0.5)

        assert debug_image_writer.write.call_count == 2

    def test_update_count_object_repo(self, object_detector, count_object_repo):
        CountDetectedObjects(object_detector, count_object_repo).execute(None, 0)
        count_object_repo.update_values.assert_called_with(
            [ObjectCount('cat', 2), ObjectCount('dog', 2), ObjectCount('rabbit', 1)])
