from abc import ABC, abstractmethod
from typing import BinaryIO, List, Dict

from counter.domain.models import Prediction, ObjectCount


class ObjectDetectorError(Exception):
    """Raised by an ObjectDetector when the model could not be reached or gave no usable answer.

    Entrypoints turn it into their own error (HTTP 502, CLI exit status 1) without knowing which
    detector or transport failed.
    """


class ObjectDetector(ABC):
    """Port for object detection: the only detector API the domain depends on.

    Implemented by FakeObjectDetector and TFSObjectDetector; another model or framework is another
    class implementing predict().
    """

    @abstractmethod
    def predict(self, image: BinaryIO) -> List[Prediction]:
        """Detect the objects in an image.

        In: image file object. Out: list of Prediction, unfiltered; ObjectDetectorError if the model fails.
        """
        raise NotImplementedError


class DebugImageWriter(ABC):
    """Port for saving a copy of an image with its predictions drawn on it, to inspect the model.

    Optional: the use cases take None when debug mode is off. Implemented by PillowDebugImageWriter;
    config.py wires it in only when DEBUG is on.
    """

    @abstractmethod
    def write(self, image: BinaryIO, predictions: List[Prediction], name: str) -> None:
        """Save the image with the predictions drawn on it.

        In: image file object, predictions to draw, file name. Out: none; leaves the image rewound.
        """
        raise NotImplementedError


class ObjectCountRepo(ABC):
    """Port for storing the running object count per class.

    Implemented by CountInMemoryRepo, CountMongoDBRepo and CountPostgresRepo; config.py picks one.
    """

    @abstractmethod
    def read_values(self, object_classes: List[str] = None) -> List[ObjectCount]:
        """Return the stored totals.

        In: optional list of class names (None = all). Out: list of ObjectCount.
        """
        raise NotImplementedError

    @abstractmethod
    def update_values(self, new_values: List[ObjectCount]):
        """Add new counts to the stored totals.

        In: list of ObjectCount. Out: none.
        """
        raise NotImplementedError

