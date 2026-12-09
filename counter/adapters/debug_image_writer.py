import logging
from typing import BinaryIO, List

from PIL import Image

from counter.adapters.images import to_rgb
from counter.debug import draw
from counter.domain.models import Prediction
from counter.domain.ports import DebugImageWriter

logger = logging.getLogger(__name__)


class PillowDebugImageWriter(DebugImageWriter):
    """Draws the predictions on the image with Pillow and saves it under tmp/debug/ (see counter/debug.py).

    Used only in debug mode (DEBUG on, the default for ENV=dev). The files are overwritten by the
    next request with the same name.
    """

    def write(self, image: BinaryIO, predictions: List[Prediction], name: str) -> None:
        """Save a copy of the image with the predictions drawn on it as tmp/debug/<name>.

        In: image file object, predictions to draw, file name. Out: none; leaves the image rewound.
        """
        image.seek(0)
        draw(predictions, to_rgb(Image.open(image)), name)  # RGB: JPEG cannot store transparency
        image.seek(0)
        logger.debug("saved debug image tmp/debug/%s with %d predictions", name, len(predictions))
