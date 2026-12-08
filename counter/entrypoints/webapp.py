from io import BytesIO
from typing import BinaryIO

from flask import Flask, jsonify, request
from werkzeug.exceptions import BadRequest, HTTPException

from counter import config
from counter.entrypoints.validation import ensure_is_image, parse_threshold

DEFAULT_THRESHOLD = 0.5


def create_app() -> Flask:
    """Build the Flask app: wire the use cases from config, register the routes and error handler.

    In: environment variables (via config). Out: Flask app.
    """
    app = Flask(__name__)

    count_action = config.get_count_action()
    find_action = config.get_find_action()

    @app.errorhandler(HTTPException)
    def handle_http_error(error: HTTPException):
        """Return any HTTP error as JSON instead of an HTML page.

        In: HTTPException. Out: ({'error': message}, status code).
        """
        return jsonify(error=error.description), error.code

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


if __name__ == '__main__':
    app = create_app()
    app.run('0.0.0.0', debug=True)
