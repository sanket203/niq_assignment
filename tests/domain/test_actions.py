from pathlib import Path
from unittest.mock import Mock

import pytest

from counter.domain.actions import CountDetectedObjects, FindDetectedObjects
from counter.domain.models import Box, ObjectCount, Prediction
from counter.domain.ports import ObjectDetector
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

    def test_update_count_object_repo(self, object_detector, count_object_repo):
        CountDetectedObjects(object_detector, count_object_repo).execute(None, 0)
        count_object_repo.update_values.assert_called_with(
            [ObjectCount('cat', 2), ObjectCount('dog', 2), ObjectCount('rabbit', 1)])
