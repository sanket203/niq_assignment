from typing import BinaryIO, List

from PIL import Image

from counter.debug import draw
from counter.domain.models import CountResponse, Prediction
from counter.domain.ports import ObjectDetector, ObjectCountRepo
from counter.domain.predictions import over_threshold, count


class FindDetectedObjects:
    """Detects the objects in an image and keeps those scoring at or above the threshold."""

    def __init__(self, object_detector: ObjectDetector):
        self.__object_detector = object_detector

    def execute(self, image: BinaryIO, threshold: float) -> List[Prediction]:
        predictions = self.__object_detector.predict(image)
        self.__debug_image(image, predictions, "all_predictions.jpg")
        valid_predictions = list(over_threshold(predictions, threshold=threshold))
        self.__debug_image(image, valid_predictions, f"valid_predictions_with_threshold_{threshold}.jpg")
        return valid_predictions

    @staticmethod
    def __debug_image(image, predictions, image_name):
        if __debug__ and image is not None:
            image = Image.open(image)
            draw(predictions, image, image_name)


class CountDetectedObjects:
    """Counts the detected objects per class and adds them to the stored totals."""

    def __init__(self, object_detector: ObjectDetector, object_count_repo: ObjectCountRepo):
        self.__find_detected_objects = FindDetectedObjects(object_detector)
        self.__object_count_repo = object_count_repo

    def execute(self, image: BinaryIO, threshold: float) -> CountResponse:
        predictions = self.__find_detected_objects.execute(image, threshold)
        object_counts = count(predictions)
        self.__object_count_repo.update_values(object_counts)
        total_objects = self.__object_count_repo.read_values()
        return CountResponse(current_objects=object_counts, total_objects=total_objects)
