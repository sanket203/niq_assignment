import logging
import os
from io import BytesIO
from typing import BinaryIO

from flask import Flask, jsonify, request
from werkzeug.exceptions import BadRequest, HTTPException

from counter import config
from counter.domain.ports import ObjectDetectorError
from counter.entrypoints.validation import ensure_is_image, parse_threshold
from counter.logs import configure_logging

DEFAULT_THRESHOLD = 0.5
DEFAULT_MAX_UPLOAD_MB = 10

logger = logging.getLogger("counter.entrypoints.webapp")  # not __name__: that is "__main__" under python -m


def create_app() -> Flask:
    """Build the Flask app: wire the use cases from config, register the routes and error handler.

    In: environment variables (via config, MAX_UPLOAD_MB and LOG_LEVEL). Out: Flask app; ValueError if a
    setting is invalid.
    """
    configure_logging()  # first, so Flask and werkzeug log through the same handler
    app = Flask(__name__)
    # Larger requests are refused with 413 before the body is read.
    app.config['MAX_CONTENT_LENGTH'] = _max_upload_bytes()

    count_action = config.get_count_action()
    find_action = config.get_find_action()
    logger.info("object counter ready: %s MAX_UPLOAD_MB=%s", config.describe(),
                app.config['MAX_CONTENT_LENGTH'] / (1024 * 1024))

    @app.errorhandler(HTTPException)
    def handle_http_error(error: HTTPException):
        """Return any HTTP error as JSON instead of an HTML page.

        In: HTTPException. Out: ({'error': message}, status code).
        """
        return jsonify(error=error.description), error.code

    @app.errorhandler(ObjectDetectorError)
    def handle_detector_error(error: ObjectDetectorError):
        """Return 502 when the model fails; the details go to the log, not to the client.

        In: ObjectDetectorError. Out: ({'error': message}, 502).
        """
        logger.error("object detector failed: %s", error)
        return jsonify(error="the object detector is unavailable, try again later"), 502

    @app.route('/object-count', methods=['POST'])
    def count_objects():
        """POST /object-count: count the objects in the image and add them to the stored totals.

        In: form fields 'file' and 'threshold'. Out: JSON with current_objects and total_objects.
        """
        image, threshold = _parse_detection_request()
        return jsonify(count_action.execute(image, threshold))

    @app.route('/predictions', methods=['POST'])
    def find_predictions():
        """POST /predictions: return the predictions scoring at or above the threshold.

        In: form fields 'file' and 'threshold'. Out: JSON {'predictions': [{class_name, score, box}, ...]}.
        """
        image, threshold = _parse_detection_request()
        return jsonify(predictions=find_action.execute(image, threshold))

    return app


def _parse_detection_request() -> tuple[BinaryIO, float]:
    """Read and validate the 'file' and 'threshold' form fields.

    In: the current request. Out: (image, threshold); BadRequest if invalid.
    """
    return _read_image(), _read_threshold()


def _read_threshold() -> float:
    """Read the 'threshold' form field, defaulting to 0.5.

    In: the current request. Out: float in [0, 1]; BadRequest if invalid.
    """
    try:
        return parse_threshold(request.form.get('threshold', DEFAULT_THRESHOLD))
    except ValueError as error:
        raise BadRequest(str(error)) from None


def _read_image() -> BinaryIO:
    """Copy the uploaded 'file' into memory and check that it is an image.

    In: the current request. Out: BytesIO at position 0; BadRequest if missing or not an image.
    """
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


def _max_upload_bytes() -> int:
    """Read the upload limit from MAX_UPLOAD_MB (default 10).

    In: environment. Out: limit in bytes; ValueError if MAX_UPLOAD_MB is not a positive number.
    """
    raw = os.environ.get('MAX_UPLOAD_MB', DEFAULT_MAX_UPLOAD_MB)
    try:
        megabytes = float(raw)
    except ValueError:
        megabytes = 0
    if not megabytes > 0:  # also rejects NaN
        raise ValueError(f"MAX_UPLOAD_MB must be a positive number, got '{raw}'")
    return int(megabytes * 1024 * 1024)


def run() -> None:
    """Start Flask's development server.

    Listens on API_HOST:API_PORT (default 127.0.0.1:5000, reachable only from this machine; set
    API_HOST=0.0.0.0 to expose it, e.g. inside a container). Flask's debugger stays off unless
    FLASK_DEBUG=1, because it lets anyone who reaches the server run code on it.

    In: environment variables. Out: none (blocks until stopped).
    """
    app = create_app()
    app.run(host=os.environ.get('API_HOST', '127.0.0.1'), port=int(os.environ.get('API_PORT', 5000)))


if __name__ == '__main__':
    run()
