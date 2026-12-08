from io import BytesIO
from typing import BinaryIO

from flask import Flask, jsonify, request
from werkzeug.exceptions import BadRequest, HTTPException

from counter import config
from counter.entrypoints.validation import ensure_is_image, parse_threshold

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
    try:
        return parse_threshold(request.form.get('threshold', DEFAULT_THRESHOLD))
    except ValueError as error:
        raise BadRequest(str(error)) from None


def _read_image() -> BinaryIO:
    uploaded_file = request.files.get('file')
    if uploaded_file is None:
        raise BadRequest("an image must be uploaded in the 'file' field")
    image = BytesIO()
    uploaded_file.save(image)
    try:
        ensure_is_image(image)
    except ValueError as error:
        raise BadRequest(str(error)) from None
    return image


if __name__ == '__main__':
    app = create_app()
    app.run('0.0.0.0', debug=True)
