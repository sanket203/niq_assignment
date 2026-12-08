"""Input checks shared by the entrypoints (Flask API and command-line runner).

Each function raises ValueError with a message meant for the user; every
entrypoint turns that into its own error form (HTTP 400, CLI usage error).
"""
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
    """Check that the file holds a readable image, then rewind it to the start.

    In: binary file object. Out: none; ValueError if it is not an image.
    """
    try:
        Image.open(image).verify()
    except (OSError, SyntaxError):
        raise ValueError("file is not a valid image") from None
    image.seek(0)
