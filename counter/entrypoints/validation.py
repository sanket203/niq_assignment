"""Input checks shared by the entrypoints (Flask API and command-line runner).

Each function raises ValueError with a message meant for the user; every
entrypoint turns that into its own error form (HTTP 400, CLI usage error).
"""
from typing import BinaryIO

from PIL import Image


def parse_threshold(raw_threshold) -> float:
    """Return `raw_threshold` as a float in [0, 1], or raise ValueError."""
    try:
        threshold = float(raw_threshold)
    except (TypeError, ValueError):
        raise ValueError(f"threshold must be a number, got '{raw_threshold}'") from None
    # Written as a range check so that NaN, which fails every comparison, is rejected too.
    if not 0 <= threshold <= 1:
        raise ValueError(f"threshold must be between 0 and 1, got '{raw_threshold}'")
    return threshold


def ensure_is_image(image: BinaryIO) -> None:
    """Raise ValueError unless `image` holds a readable image; leave it rewound to the start."""
    try:
        Image.open(image).verify()
    except (OSError, SyntaxError):
        raise ValueError("file is not a valid image") from None
    image.seek(0)
