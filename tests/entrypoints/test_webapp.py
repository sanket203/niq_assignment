import io
from pathlib import Path

import pytest

from flask import Flask

from counter.adapters.object_detector import FakeObjectDetector
from counter.domain.ports import ObjectDetectorError
from counter.entrypoints import webapp
from counter.entrypoints.webapp import create_app

ENDPOINTS = ['/object-count', '/predictions']

# What FakeObjectDetector returns for any image.
FAKE_CAT = {
    'class_name': 'cat',
    'score': 0.999190748,
    'box': {'xmin': 0.367288858, 'ymin': 0.278333426, 'xmax': 0.735821366, 'ymax': 0.6988855},
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv('ENV', 'dev')
    monkeypatch.delenv('OBJECT_DETECTOR', raising=False)
    monkeypatch.delenv('COUNT_REPO', raising=False)
    monkeypatch.setenv('DEBUG', 'false')  # no debug images from these tests
    app = create_app()
    app.config['TESTING'] = True
    with app.test_client() as client:
        yield client


def image_file(name='boy.jpg'):
    image_path = Path(__file__).parents[2] / 'resources' / 'images' / name
    return io.BytesIO(image_path.read_bytes()), name


def post(client, endpoint, **form):
    return client.post(endpoint, data=form, content_type='multipart/form-data')


def test_object_count_returns_current_and_total_counts(client):
    response = post(client, '/object-count', threshold='0.9', file=image_file())

    assert response.status_code == 200
    assert response.get_json() == {
        'current_objects': [{'object_class': 'cat', 'count': 1}],
        'total_objects': [{'object_class': 'cat', 'count': 1}],
    }


def test_predictions_returns_predictions_over_threshold(client):
    response = post(client, '/predictions', threshold='0.9', file=image_file())

    assert response.status_code == 200
    assert response.get_json() == {'predictions': [FAKE_CAT]}


def test_predictions_returns_empty_list_when_nothing_passes_threshold(client):
    response = post(client, '/predictions', threshold='1', file=image_file())

    assert response.status_code == 200
    assert response.get_json() == {'predictions': []}


def test_predictions_does_not_change_stored_counts(client):
    assert post(client, '/predictions', threshold='0.5', file=image_file()).status_code == 200

    response = post(client, '/object-count', threshold='0.5', file=image_file())

    assert response.get_json()['total_objects'] == [{'object_class': 'cat', 'count': 1}]


@pytest.mark.parametrize('endpoint', ENDPOINTS)
def test_threshold_defaults_to_one_half(client, endpoint):
    response = post(client, endpoint, file=image_file())

    assert response.status_code == 200


@pytest.mark.parametrize('endpoint', ENDPOINTS)
@pytest.mark.parametrize('threshold', ['abc', '', '1.5', '-0.1', 'nan'])
def test_invalid_threshold_is_rejected(client, endpoint, threshold):
    response = post(client, endpoint, threshold=threshold, file=image_file())

    assert response.status_code == 400
    assert 'threshold' in response.get_json()['error']


@pytest.mark.parametrize('endpoint', ENDPOINTS)
def test_missing_file_is_rejected(client, endpoint):
    response = post(client, endpoint, threshold='0.5')

    assert response.status_code == 400
    assert "'file'" in response.get_json()['error']


@pytest.mark.parametrize('endpoint', ENDPOINTS)
def test_non_image_file_is_rejected(client, endpoint):
    response = post(client, endpoint, threshold='0.5', file=(io.BytesIO(b'not an image'), 'notes.txt'))

    assert response.status_code == 400
    assert response.get_json() == {'error': 'file is not a valid image'}


def make_client(monkeypatch, **env):
    """A test client for an app created with extra environment variables."""
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    app = create_app()
    app.config['TESTING'] = True
    return app.test_client()


@pytest.mark.parametrize('endpoint', ENDPOINTS)
def test_upload_over_the_limit_is_rejected_with_413(client, monkeypatch, endpoint):
    small_client = make_client(monkeypatch, MAX_UPLOAD_MB='0.05')  # about 52 KB; boy.jpg is 88 KB

    response = post(small_client, endpoint, threshold='0.5', file=image_file('boy.jpg'))

    assert response.status_code == 413
    assert 'error' in response.get_json()


def test_upload_limit_defaults_to_10_mb(client):
    assert client.application.config['MAX_CONTENT_LENGTH'] == 10 * 1024 * 1024


def test_upload_under_the_limit_is_accepted(client, monkeypatch):
    response = post(make_client(monkeypatch, MAX_UPLOAD_MB='1'), '/predictions', file=image_file('boy.jpg'))

    assert response.status_code == 200


@pytest.mark.parametrize('value', ['abc', '0', '-1', 'nan'])
def test_invalid_upload_limit_stops_startup(client, monkeypatch, value):
    monkeypatch.setenv('MAX_UPLOAD_MB', value)

    with pytest.raises(ValueError, match="MAX_UPLOAD_MB must be a positive number"):
        create_app()


@pytest.mark.parametrize('endpoint', ENDPOINTS)
def test_detector_failure_returns_502_without_internal_details(client, monkeypatch, endpoint):
    def failing_predict(self, image):
        raise ObjectDetectorError("cannot reach TF Serving at http://10.0.0.7:8501/v1/models/x:predict")
    monkeypatch.setattr(FakeObjectDetector, 'predict', failing_predict)

    response = post(make_client(monkeypatch), endpoint, threshold='0.5', file=image_file())

    assert response.status_code == 502
    assert response.get_json() == {'error': 'the object detector is unavailable, try again later'}


def test_detector_failure_details_go_to_the_log(client, monkeypatch, caplog):
    def failing_predict(self, image):
        raise ObjectDetectorError("cannot reach TF Serving at http://10.0.0.7:8501")
    monkeypatch.setattr(FakeObjectDetector, 'predict', failing_predict)

    post(make_client(monkeypatch), '/predictions', threshold='0.5', file=image_file())

    assert [(r.name, r.levelname, r.getMessage()) for r in caplog.records if r.levelname == 'ERROR'] == [
        ('counter.entrypoints.webapp', 'ERROR', 'object detector failed: cannot reach TF Serving at http://10.0.0.7:8501')]


def test_startup_logs_the_chosen_adapters(monkeypatch, caplog):
    caplog.set_level('INFO', logger='counter.entrypoints.webapp')
    monkeypatch.setenv('ENV', 'dev')
    monkeypatch.setenv('DEBUG', 'false')
    monkeypatch.delenv('OBJECT_DETECTOR', raising=False)
    monkeypatch.delenv('COUNT_REPO', raising=False)

    create_app()

    assert 'object counter ready: OBJECT_DETECTOR=fake COUNT_REPO=memory DEBUG=false MAX_UPLOAD_MB=10.0' in caplog.messages


@pytest.fixture
def flask_run(monkeypatch):
    """Capture the arguments of Flask.run instead of starting a server."""
    calls = []
    monkeypatch.setattr(Flask, 'run', lambda self, *args, **kwargs: calls.append((self, args, kwargs)))
    for name in ('API_HOST', 'API_PORT', 'FLASK_DEBUG'):
        monkeypatch.delenv(name, raising=False)
    return calls


def test_server_listens_on_localhost_without_debugger_by_default(client, flask_run):
    webapp.run()

    app, args, kwargs = flask_run[0]
    assert args == ()
    assert kwargs == {'host': '127.0.0.1', 'port': 5000}  # no debug=True
    assert app.debug is False


def test_server_address_can_be_overridden(client, monkeypatch, flask_run):
    monkeypatch.setenv('API_HOST', '0.0.0.0')
    monkeypatch.setenv('API_PORT', '8080')

    webapp.run()

    assert flask_run[0][2] == {'host': '0.0.0.0', 'port': 8080}


def png_declaring(width, height):
    """A tiny PNG file that declares a width x height image (all black, so it compresses to a few KB)."""
    from PIL import Image
    limit, Image.MAX_IMAGE_PIXELS = Image.MAX_IMAGE_PIXELS, None  # allow creating it
    try:
        data = io.BytesIO()
        Image.new('1', (width, height)).save(data, 'PNG')
    finally:
        Image.MAX_IMAGE_PIXELS = limit
    return io.BytesIO(data.getvalue()), 'huge.png'


@pytest.mark.parametrize('width, height', [(10000, 10000),   # 100 M pixels: Pillow only warns
                                           (20000, 10000)])  # 200 M pixels: Pillow refuses
def test_image_with_too_many_pixels_is_rejected_with_400(client, width, height):
    response = post(client, '/predictions', threshold='0.5', file=png_declaring(width, height))

    assert response.status_code == 400
    assert 'too many pixels' in response.get_json()['error']


@pytest.mark.parametrize('mode, fmt', [('L', 'JPEG'), ('RGBA', 'PNG'), ('P', 'PNG')])
def test_non_rgb_upload_works_with_debug_images_on(client, monkeypatch, tmp_path, mode, fmt):
    from PIL import Image
    monkeypatch.chdir(tmp_path)  # debug images go to ./tmp/debug
    upload = io.BytesIO()
    Image.open(image_file('cat.jpg')[0]).convert(mode).save(upload, fmt)
    upload.seek(0)

    response = post(make_client(monkeypatch, DEBUG='true'), '/object-count', file=(upload, f'cat.{fmt.lower()}'))

    assert response.status_code == 200
    assert len(list((tmp_path / 'tmp' / 'debug').iterdir())) == 2
