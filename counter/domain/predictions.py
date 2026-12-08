from functools import reduce
from typing import List

from counter.domain.models import Prediction, ObjectCount


def over_threshold(predictions: List[Prediction], threshold: float):
    """Keep the predictions whose score is at or above the threshold.

    In: list of Prediction, threshold. Out: lazy iterator (filter) of Prediction.
    """
    return filter(lambda prediction: prediction.score >= threshold, predictions)


def count(predictions: List[Prediction]) -> List[ObjectCount]:
    """Count the predictions per class.

    In: list of Prediction. Out: list of ObjectCount, one per class, in first-seen order.
    """
    object_classes = map(lambda prediction: prediction.class_name, predictions)
    object_classes_counter = reduce(__count_object_classes, object_classes, {})
    return [ObjectCount(object_class, occurrences) for object_class, occurrences in object_classes_counter.items()]


def __count_object_classes(class_counter: dict, object_class: str):
    """reduce() step: add one to the tally for `object_class`.

    In: dict class -> count, one class name. Out: the same dict, updated.
    """
    class_counter[object_class] = class_counter.get(object_class, 0) + 1
    return class_counter
