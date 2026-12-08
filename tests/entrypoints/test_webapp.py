import io
from pathlib import Path

import pytest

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
