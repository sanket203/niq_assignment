"""Unit tests for TFSObjectDetector's HTTP handling. requests.post is replaced, so no server is needed."""
import json
from io import BytesIO
from pathlib import Path

import pytest
import requests
from PIL import Image

from counter.adapters import object_detector
from counter.adapters.object_detector import TFSObjectDetector
from counter.domain.ports import ObjectDetectorError

CAT_IMAGE = Path(__file__).parents[2] / 'resources' / 'images' / 'cat.jpg'

ONE_CAT = {'predictions': [{
    'num_detections': 1,
    'detection_boxes': [[0.2, 0.1, 0.6, 0.5]],
    'detection_scores': [0.98],
    'detection_classes': [17],  # 'cat' in the COCO label map
}]}


class FakeResponse:
    def __init__(self, status_code=200, body=None, text=''):
        self.status_code = status_code
        self.text = text
        self._body = body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error", response=self)

    def json(self):
        if self._body is None:
            raise ValueError("not JSON")
        return self._body


@pytest.fixture
def post(monkeypatch):
    """Replace requests.post in the adapter; set `post.result` to a response or an exception."""
    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        if isinstance(fake_post.result, Exception):
            raise fake_post.result
        return fake_post.result

    fake_post.calls = calls
    fake_post.result = FakeResponse(body=ONE_CAT)
    monkeypatch.setattr(object_detector.requests, 'post', fake_post)
    return fake_post


def detect(timeout_seconds=10.0):
    detector = TFSObjectDetector('tfs.example', 8501, 'model', timeout_seconds=timeout_seconds)
    return detector.predict(BytesIO(CAT_IMAGE.read_bytes()))


def test_successful_reply_is_parsed(post):
    predictions = detect()

    assert [(p.class_name, p.score) for p in predictions] == [('cat', 0.98)]


def test_debug_log_names_the_url_and_detections_but_not_the_pixels(post, caplog):
    caplog.set_level('DEBUG', logger='counter.adapters.object_detector')

    detect()

    messages = [record.getMessage() for record in caplog.records]
    assert messages[0].startswith('sending a ') and messages[0].endswith(
        'image to TF Serving at http://tfs.example:8501/v1/models/model:predict')
    assert messages[1].startswith('TF Serving answered in ') and messages[1].endswith(' ms with 1 detections')
    assert all(len(message) < 200 for message in messages)


def test_request_has_a_timeout(post):
    detect(timeout_seconds=2.5)

    url, kwargs = post.calls[0]
    assert url == 'http://tfs.example:8501/v1/models/model:predict'
    assert kwargs['timeout'] == 2.5


@pytest.mark.parametrize('status', [400, 404, 500, 503])
def test_error_status_raises_detector_error(post, status):
    post.result = FakeResponse(status_code=status, text='{"error": "model not found"}')

    with pytest.raises(ObjectDetectorError, match=f"TF Serving answered {status}: .*model not found"):
        detect()


def test_timeout_raises_detector_error(post):
    post.result = requests.ReadTimeout("read timed out")

    with pytest.raises(ObjectDetectorError, match="did not answer within 10.0 s"):
        detect()


def test_connection_failure_raises_detector_error(post):
    post.result = requests.ConnectionError("connection refused")

    with pytest.raises(ObjectDetectorError, match="cannot reach TF Serving .*connection refused"):
        detect()


@pytest.mark.parametrize('response', [FakeResponse(body=None), FakeResponse(body={'error': 'x'}),
                                      FakeResponse(body={'predictions': []})])
def test_reply_without_predictions_raises_detector_error(post, response):
    post.result = response

    with pytest.raises(ObjectDetectorError, match="reply without predictions"):
        detect()


def one_detection(**overrides):
    """A reply with one detection, with some of its fields replaced or removed (value None)."""
    detection = dict(ONE_CAT['predictions'][0], **overrides)
    return {'predictions': [{key: value for key, value in detection.items() if value is not None}]}


@pytest.mark.parametrize('reply', [
    one_detection(num_detections=None),          # field missing
    one_detection(detection_scores=None),        # field missing
    one_detection(detection_classes=[999]),      # class id not in the COCO label map
    one_detection(num_detections=2),             # more detections announced than sent
    one_detection(detection_boxes=[[0.2, 0.1]]), # box with too few coordinates
], ids=['no-num_detections', 'no-detection_scores', 'unknown-class', 'too-few-detections', 'short-box'])
def test_unreadable_detections_raise_detector_error(post, reply):
    post.result = FakeResponse(body=reply)

    with pytest.raises(ObjectDetectorError, match="detections that cannot be read"):
        detect()


def image_in_mode(mode, fmt):
    data = BytesIO()
    Image.open(CAT_IMAGE).convert(mode).save(data, fmt)
    data.seek(0)
    return data


@pytest.mark.parametrize('mode, fmt', [('RGB', 'JPEG'), ('L', 'JPEG'), ('RGBA', 'PNG'), ('LA', 'PNG'),
                                       ('P', 'PNG'), ('1', 'PNG'), ('CMYK', 'JPEG'), ('I;16', 'PNG')])
def test_any_image_mode_is_sent_as_height_width_3_pixels(post, mode, fmt):
    detector = TFSObjectDetector('tfs.example', 8501, 'model')

    detector.predict(image_in_mode(mode, fmt))

    instances = json.loads(post.calls[0][1]['data'])['instances']
    pixels = instances[0]
    assert (len(instances), len(pixels), len(pixels[0]), len(pixels[0][0])) == (1, 361, 640, 3)
    assert all(0 <= value <= 255 for value in pixels[180][320])


def test_rgb_pixels_are_sent_unchanged(post):
    TFSObjectDetector('tfs.example', 8501, 'model').predict(BytesIO(CAT_IMAGE.read_bytes()))

    sent = json.loads(post.calls[0][1]['data'])['instances'][0]
    with Image.open(CAT_IMAGE) as original:
        assert tuple(sent[100][200]) == original.getpixel((200, 100))
