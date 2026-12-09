from dataclasses import dataclass
from typing import List


@dataclass
class Box:
    """Bounding box of a detected object, in coordinates relative to the image size (0 to 1).

    (xmin, ymin) is the top-left corner and (xmax, ymax) the bottom-right.
    """

    xmin: float
    ymin: float
    xmax: float
    ymax: float


@dataclass
class Prediction:
    """One object found by a detector: its class name, confidence score (0 to 1) and box.

    Returned by POST /predictions.
    """

    class_name: str
    score: float
    box: Box


@dataclass
class ObjectCount:
    """Number of objects of one class.

    Used both for the counts in one image and for the running totals stored by a repository.
    """

    object_class: str
    count: int


@dataclass
class CountResponse:
    """Result of counting one image, returned by POST /object-count and the CLI.

    current_objects are the counts in this image; total_objects are the totals across all requests.
    """

    current_objects: List[ObjectCount]
    total_objects: List[ObjectCount]
