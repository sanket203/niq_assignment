import logging
from typing import BinaryIO, List, Optional

from counter.domain.models import CountResponse, Prediction
from counter.domain.ports import DebugImageWriter, ObjectDetector, ObjectCountRepo
from counter.domain.predictions import over_threshold, count

logger = logging.getLogger(__name__)


class FindDetectedObjects:
    """Detects the objects in an image and keeps those scoring at or above the threshold.

    Use case behind POST /predictions. Read-only: it does not change the stored totals.
    """

    def __init__(self, object_detector: ObjectDetector,
                 debug_image_writer: Optional[DebugImageWriter] = None):
        """Keep the detector to use and, in debug mode, the debug image writer.

        In: ObjectDetector, optional DebugImageWriter (None = debug mode off). Out: none.
        """
        self.__object_detector = object_detector
        self.__debug_image_writer = debug_image_writer

    def execute(self, image: BinaryIO, threshold: float) -> List[Prediction]:
        """Detect the objects and keep those scoring at or above the threshold.

        In debug mode, also saves the image twice: with all predictions, and with those kept.

        In: image file object, threshold. Out: list of Prediction.
        """
        predictions = self.__object_detector.predict(image)
        self.__debug_image(image, predictions, "all_predictions.jpg")
        valid_predictions = list(over_threshold(predictions, threshold=threshold))
        logger.debug("%d of %d predictions scored at or above %s",
                     len(valid_predictions), len(predictions), threshold)
        self.__debug_image(image, valid_predictions, f"valid_predictions_with_threshold_{threshold}.jpg")
        return valid_predictions

    def __debug_image(self, image, predictions, image_name):
        """In debug mode, save a copy of the image with the predictions drawn on it; otherwise do nothing.

        In: image file object, predictions, file name. Out: none.
        """
        if self.__debug_image_writer is not None:
            self.__debug_image_writer.write(image, predictions, image_name)


class CountDetectedObjects:
    """Counts the detected objects per class and adds them to the stored totals.

    Use case behind POST /object-count and the CLI. It reuses FindDetectedObjects, so both use cases
    apply the threshold the same way.
    """

    def __init__(self, object_detector: ObjectDetector, object_count_repo: ObjectCountRepo,
                 debug_image_writer: Optional[DebugImageWriter] = None):
        """Reuse FindDetectedObjects for detection and keep the repository.

        In: ObjectDetector, ObjectCountRepo, optional DebugImageWriter (None = debug mode off). Out: none.
        """
        self.__find_detected_objects = FindDetectedObjects(object_detector, debug_image_writer)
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
