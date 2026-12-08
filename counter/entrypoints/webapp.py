from io import BytesIO
from typing import BinaryIO

from flask import Flask, jsonify, request
from PIL import Image
from werkzeug.exceptions import BadRequest, HTTPException

from counter import config

DEFAULT_THRESHOLD = 0.5


def create_app() -> Flask:
    app = Flask(__name__)

    count_action = config.get_count_action()
    find_action = config.get_find_action()

    @app.errorhandler(HTTPException)
    def handle_http_error(error: HTTPException):
        return jsonify(error=error.description), error.code

    @app.route('/object-count', methods=['POST'])
    def count_objects():
        image, threshold = _parse_detection_request()
        return jsonify(count_action.execute(image, threshold))

    @app.route('/predictions', methods=['POST'])
    def find_predictions():
        image, threshold = _parse_detection_request()
        return jsonify(predictions=find_action.execute(image, threshold))

    return app


def _parse_detection_request() -> tuple[BinaryIO, float]:
    """Read and validate the 'threshold' and 'file' form fields; raise BadRequest if invalid."""
    return _read_image(), _read_threshold()


def _read_threshold() -> float:
    raw_threshold = request.form.get('threshold', DEFAULT_THRESHOLD)
    try:
        threshold = float(raw_threshold)
    except ValueError:
        raise BadRequest(f"threshold must be a number, got '{raw_threshold}'") from None
    # Written as a range check so that NaN, which fails every comparison, is rejected too.
    if not 0 <= threshold <= 1:
        raise BadRequest(f"threshold must be between 0 and 1, got '{raw_threshold}'")
    return threshold


def _read_image() -> BinaryIO:
    uploaded_file = request.files.get('file')
    if uploaded_file is None:
        raise BadRequest("an image must be uploaded in the 'file' field")
    image = BytesIO()
    uploaded_file.save(image)
    _ensure_is_image(image)
    return image


def _ensure_is_image(image: BytesIO) -> None:
    try:
        Image.open(image).verify()
    except (OSError, SyntaxError):
        raise BadRequest("file is not a valid image") from None
    image.seek(0)


if __name__ == '__main__':
    app = create_app()
    app.run('0.0.0.0', debug=True)
