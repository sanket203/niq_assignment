"""Command-line runner: count the objects in one image.

    python -m counter.entrypoints.main IMAGE THRESHOLD

Invalid input exits with status 2 and a usage message (argparse convention);
invalid configuration or a failing object detector exits with status 1.
"""
import argparse
import sys
from io import BytesIO
from typing import Optional, Sequence

from counter import config
from counter.domain.ports import ObjectDetectorError
from counter.entrypoints.validation import ensure_is_image, parse_threshold


def _threshold(raw_threshold: str) -> float:
    """argparse type for the threshold argument.

    In: raw string. Out: float in [0, 1]; ArgumentTypeError if invalid.
    """
    try:
        return parse_threshold(raw_threshold)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def _build_parser() -> argparse.ArgumentParser:
    """Define the command-line arguments: image path and threshold.

    In: nothing. Out: ArgumentParser.
    """
    parser = argparse.ArgumentParser(
        prog='python -m counter.entrypoints.main',
        description='Detect the objects in an image and count those scoring at or above the threshold.',
    )
    parser.add_argument('image', help='path to the image file')
    parser.add_argument('threshold', type=_threshold, help='minimum confidence score, between 0 and 1')
    return parser


def _read_image(parser: argparse.ArgumentParser, path: str) -> BytesIO:
    """Read the image file into memory and check that it is an image.

    In: parser (to report errors), file path. Out: BytesIO; exits with status 2 on failure.
    """
    try:
        with open(path, 'rb') as file:
            image = BytesIO(file.read())
    except OSError as error:
        parser.error(f"cannot read image '{path}': {error.strerror}")
    try:
        ensure_is_image(image)
    except ValueError as error:
        parser.error(f"'{path}': {error}")
    return image


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the CLI: parse the arguments, count the objects and print the result.

    In: argument list (default sys.argv[1:]). Out: exit status, 0 ok or 1 configuration or detector error.
    """
    parser = _build_parser()
    args = parser.parse_args(argv)
    image = _read_image(parser, args.image)

    try:
        count_action = config.get_count_action()
    except ValueError as error:
        print(f"configuration error: {error}", file=sys.stderr)
        return 1

    try:
        print(count_action.execute(image, args.threshold))
    except ObjectDetectorError as error:
        print(f"object detector error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
