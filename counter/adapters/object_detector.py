import json
import logging
import time
from typing import List, BinaryIO

import numpy as np
import requests
from PIL import Image

from counter.adapters.images import to_rgb
from counter.domain.models import Prediction, Box
from counter.domain.ports import ObjectDetector, ObjectDetectorError

logger = logging.getLogger(__name__)


class FakeObjectDetector(ObjectDetector):
    """Detector that returns a fixed answer without calling a model.

    The default for ENV=dev and used by the tests, so neither needs TF Serving running.
    """

    def predict(self, image: BinaryIO) -> List[Prediction]:
        """Return one fixed 'cat' prediction, whatever the image (for tests and dev).

        In: image file object (ignored). Out: list with one Prediction.
        """
        return [Prediction(class_name='cat',
                           score=0.999190748,
                           box=Box(xmin=0.367288858, ymin=0.278333426,
                                   xmax=0.735821366, ymax=0.6988855)
                           ),
                ]


class TFSObjectDetector(ObjectDetector):
    """Detects objects by calling a TensorFlow Serving model over its REST API.

    The image is sent as a JSON list of pixel values, so requests are large. Class ids are turned
    into names with the COCO label map, so only models trained on the 80 COCO classes fit as is.
    """

    def __init__(self, host, port, model, timeout_seconds: float = 10.0):
        """Build the TF Serving REST URL for the model and load the COCO label map.

        In: host, port, model name, seconds to wait for the connection and for the reply. Out: none.
        """
        self.url = f"http://{host}:{port}/v1/models/{model}:predict"
        self.timeout_seconds = timeout_seconds
        self.classes_dict = self.__build_classes_dict()

    def predict(self, image: BinaryIO) -> List[Prediction]:
        """Send the image to TF Serving and convert its reply into domain predictions.

        In: image file object. Out: list of Prediction (class, score, box), unfiltered.
        Raises ObjectDetectorError if TF Serving is unreachable, too slow, answers with an error
        status, sends a reply without predictions, or sends detections that cannot be read (missing
        fields, or a class id the label map does not know).
        """
        np_image = self.__to_np_array(image)
        predict_request = '{"instances" : %s}' % np.expand_dims(np_image, 0).tolist()
        logger.debug("sending a %dx%d image to TF Serving at %s", np_image.shape[1], np_image.shape[0], self.url)
        started = time.monotonic()
        try:
            response = requests.post(self.url, data=predict_request, timeout=self.timeout_seconds)
            response.raise_for_status()
            predictions = response.json()['predictions'][0]
        except requests.Timeout:
            raise ObjectDetectorError(
                f"TF Serving did not answer within {self.timeout_seconds} s ({self.url})") from None
        except requests.HTTPError as error:
            raise ObjectDetectorError(
                f"TF Serving answered {response.status_code}: {response.text[:200]}") from error
        except requests.RequestException as error:
            raise ObjectDetectorError(f"cannot reach TF Serving at {self.url}: {error}") from error
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise ObjectDetectorError(f"TF Serving sent a reply without predictions: {error!r}") from error
        try:
            domain_predictions = self.__raw_predictions_to_domain(predictions)
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise ObjectDetectorError(
                f"TF Serving sent detections that cannot be read: {error!r}") from error
        logger.debug("TF Serving answered in %.0f ms with %d detections",
                     (time.monotonic() - started) * 1000, len(domain_predictions))
        return domain_predictions

    @staticmethod
    def __build_classes_dict():
        """Load the COCO label map from JSON.

        In: nothing. Out: dict of class id (int) -> display name.
        """
        with open('counter/adapters/mscoco_label_map.json') as json_file:
            labels = json.load(json_file)
            return {label['id']: label['display_name'] for label in labels}

    @staticmethod
    def __to_np_array(image: BinaryIO):
        """Decode the image into a height x width x 3 array of 8-bit RGB pixels, the model's input.

        Any mode is accepted (greyscale, palette, transparent, CMYK, 16-bit); see to_rgb. The array is
        built from Pillow's buffer in one step, not pixel by pixel.

        In: image file object. Out: uint8 numpy array of shape (height, width, 3).
        """
        with Image.open(image) as opened:
            return np.asarray(to_rgb(opened), dtype=np.uint8)

    def __raw_predictions_to_domain(self, raw_predictions: dict) -> List[Prediction]:
        """Turn TF Serving's raw output into Predictions (its boxes come as [ymin, xmin, ymax, xmax]).

        In: dict of detection arrays for one image. Out: list of Prediction.
        """
        num_detections = int(raw_predictions.get('num_detections'))
        predictions = []
        for i in range(0, num_detections):
            detection_box = raw_predictions['detection_boxes'][i]
            box = Box(xmin=detection_box[1], ymin=detection_box[0], xmax=detection_box[3], ymax=detection_box[2])
            detection_score = raw_predictions['detection_scores'][i]
            detection_class = raw_predictions['detection_classes'][i]
            class_name = self.classes_dict[detection_class]
            predictions.append(Prediction(class_name=class_name, score=detection_score, box=box))
        return predictions
