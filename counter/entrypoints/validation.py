"""Input checks shared by the entrypoints (Flask API and command-line runner).

Each function raises ValueError with a message meant for the user; every
entrypoint turns that into its own error form (HTTP 400, CLI usage error).
"""
import warnings
from typing import BinaryIO

from PIL import Image


def parse_threshold(raw_threshold) -> float:
    """Convert the threshold to a float and check it is in [0, 1].

    In: string or number. Out: float in [0, 1]; ValueError otherwise.
    """
    try:
        threshold = float(raw_threshold)
    except (TypeError, ValueError):
        raise ValueError(f"threshold must be a number, got '{raw_threshold}'") from None
    # Written as a range check so that NaN, which fails every comparison, is rejected too.
    if not 0 <= threshold <= 1:
        raise ValueError(f"threshold must be between 0 and 1, got '{raw_threshold}'")
    return threshold


def ensure_is_image(image: BinaryIO) -> None:
    """Check that the file holds a readable image of a sensible size, then rewind it to the start.

    A small file can declare a huge image (a "decompression bomb"). Pillow warns above
    Image.MAX_IMAGE_PIXELS (about 89 million) and refuses above twice that; both are rejected here,
    before any pixels are decoded.

    In: binary file object. Out: none; ValueError if it is not an image or has too many pixels.
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            Image.open(image).verify()
    except (Image.DecompressionBombWarning, Image.DecompressionBombError):
        raise ValueError(f"image has too many pixels (limit {Image.MAX_IMAGE_PIXELS:,})") from None
    except (OSError, SyntaxError):
        raise ValueError("file is not a valid image") from None
    image.seek(0)
