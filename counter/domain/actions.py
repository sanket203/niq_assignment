from typing import BinaryIO, List

from PIL import Image

from counter.debug import draw
from counter.domain.models import CountResponse, Prediction
from counter.domain.ports import ObjectDetector, ObjectCountRepo
from counter.domain.predictions import over_threshold, count


class FindDetectedObjects:
    """Detects the objects in an image and keeps those scoring at or above the threshold.

    Use case behind POST /predictions. Read-only: it does not change the stored totals.
    """

    def __init__(self, object_detector: ObjectDetector):
        """Keep the detector to use.

        In: ObjectDetector. Out: none.
        """
        self.__object_detector = object_detector

    def execute(self, image: BinaryIO, threshold: float) -> List[Prediction]:
        """Detect the objects and keep those scoring at or above the threshold (also writes debug images).

        In: image file object, threshold. Out: list of Prediction.
        """
        predictions = self.__object_detector.predict(image)
        self.__debug_image(image, predictions, "all_predictions.jpg")
        valid_predictions = list(over_threshold(predictions, threshold=threshold))
        self.__debug_image(image, valid_predictions, f"valid_predictions_with_threshold_{threshold}.jpg")
        return valid_predictions

    @staticmethod
    def __debug_image(image, predictions, image_name):
        """Save a copy of the image with the predictions drawn on it, unless Python runs with -O.

        In: image file object, predictions, file name. Out: none.
        """
        if __debug__ and image is not None:
            image = Image.open(image)
            draw(predictions, image, image_name)


class CountDetectedObjects:
    """Counts the detected objects per class and adds them to the stored totals.

    Use case behind POST /object-count and the CLI. It reuses FindDetectedObjects, so both use cases
    apply the threshold the same way.
    """

    def __init__(self, object_detector: ObjectDetector, object_count_repo: ObjectCountRepo):
        """Reuse FindDetectedObjects for detection and keep the repository.

        In: ObjectDetector, ObjectCountRepo. Out: none.
        """
        self.__find_detected_objects = FindDetectedObjects(object_detector)
        self.__object_count_repo = object_count_repo

    def execute(self, image: BinaryIO, threshold: float) -> CountResponse:
        """Count this image's objects per class, add them to the stored totals and return both.

        In: image file object, threshold. Out: CountResponse(current_objects, total_objects).
        """
        predictions = self.__find_detected_objects.execute(image, threshold)
        object_counts = count(predictions)
        self.__object_count_repo.update_values(object_counts)
        total_objects = self.__object_count_repo.read_values()
        return CountResponse(current_objects=object_counts, total_objects=total_objects)
