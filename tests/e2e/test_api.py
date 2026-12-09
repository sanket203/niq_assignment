"""End-to-end tests: HTTP requests through the API, TF Serving with the real model, and a database.

Run with `make test-e2e`, which starts the whole stack (`make up`) and then runs `pytest -m e2e`.
`make test-e2e COUNT_REPO=postgres` runs them with the totals in PostgreSQL instead of MongoDB.
E2E_BASE_URL points them at another deployment (default http://localhost:8080).

The expected detections are those of the pinned model (SSD MobileNet v2 COCO, checked by SHA-256 in
scripts/download-model.sh) on the images in resources/images. Thresholds are chosen away from any
score, so the expected classes do not depend on rounding. Totals persist between runs, so the tests
check how much they grow, never their absolute values; they assume no other client is counting at the
same time. They fail, not skip, when the API cannot be reached.
"""
import os
from pathlib import Path

import pytest
import requests

pytestmark = pytest.mark.e2e

BASE_URL = os.environ.get("E2E_BASE_URL", "http://localhost:8080").rstrip("/")
IMAGES = Path(__file__).resolve().parents[2] / "resources" / "images"
README = Path(__file__).resolve().parents[2] / "README.md"
TIMEOUT_SECONDS = 60


@pytest.fixture(scope="module", autouse=True)
def api_is_up():
    """Fail every test in this module at once, with the command to run, if the API cannot be reached."""
    try:
        requests.get(f"{BASE_URL}/", timeout=5)
    except requests.RequestException as error:
        pytest.fail(f"cannot reach the API at {BASE_URL}: {error}\n"
                    "Start the stack with `make up`, or set E2E_BASE_URL.", pytrace=False)


def post(endpoint: str, image: Path, threshold=None) -> requests.Response:
    """Send `image` to `endpoint` the way a client does: multipart form with 'file' and 'threshold'."""
    data = {} if threshold is None else {"threshold": str(threshold)}
    with open(image, "rb") as file:
        return requests.post(f"{BASE_URL}/{endpoint}", data=data, files={"file": (image.name, file)},
                             timeout=TIMEOUT_SECONDS)


def count_image(name: str, threshold=None) -> dict:
    """POST /object-count; return the JSON body after checking the status."""
    response = post("object-count", IMAGES / name, threshold)
    assert response.status_code == 200, response.text
    return response.json()


def find_predictions(name: str, threshold=None) -> list:
    """POST /predictions; return the list of predictions after checking the status."""
    response = post("predictions", IMAGES / name, threshold)
    assert response.status_code == 200, response.text
    return response.json()["predictions"]


def as_dict(object_counts: list) -> dict:
    """[{'object_class': 'cat', 'count': 1}, ...] -> {'cat': 1, ...}."""
    return {item["object_class"]: item["count"] for item in object_counts}


@pytest.mark.parametrize("image, threshold, expected", [
    ("cat.jpg", 0.9, {"cat": 1}),
    ("boy.jpg", 0.9, {"person": 1}),
    ("food.jpg", 0.9, {"cup": 1, "bowl": 1}),
    ("food.jpg", 0.7, {"cup": 1, "bowl": 1, "dining table": 3}),
])
def test_object_count_returns_the_models_counts(image, threshold, expected):
    assert as_dict(count_image(image, threshold)["current_objects"]) == expected


def test_totals_grow_by_the_counts_of_each_request():
    before = as_dict(count_image("food.jpg", 0.7)["total_objects"])
    body = count_image("food.jpg", 0.7)
    current, after = as_dict(body["current_objects"]), as_dict(body["total_objects"])
    assert {name: after[name] - before[name] for name in current} == current


def test_predictions_do_not_change_the_totals():
    before = as_dict(count_image("cat.jpg", 0.9)["total_objects"])
    find_predictions("cat.jpg", 0.9)
    find_predictions("food.jpg", 0.5)
    after = as_dict(count_image("cat.jpg", 0.9)["total_objects"])
    assert after["cat"] - before["cat"] == 1  # the second count only
    assert {name: count for name, count in after.items() if name != "cat"} == \
           {name: count for name, count in before.items() if name != "cat"}


def test_predictions_have_classes_scores_and_boxes():
    predictions = find_predictions("cat.jpg", 0.9)
    assert [prediction["class_name"] for prediction in predictions] == ["cat"]
    cat = predictions[0]
    assert 0.9 <= cat["score"] <= 1
    box = cat["box"]
    assert 0 <= box["xmin"] < box["xmax"] <= 1
    assert 0 <= box["ymin"] < box["ymax"] <= 1


def test_threshold_filters_predictions():
    low, high = find_predictions("cat.jpg", 0.5), find_predictions("cat.jpg", 0.9)
    assert sorted(prediction["class_name"] for prediction in low) == ["car", "cat"]
    assert [prediction["class_name"] for prediction in high] == ["cat"]
    assert all(prediction["score"] >= 0.5 for prediction in low)


def test_threshold_defaults_to_one_half():
    assert find_predictions("food.jpg") == find_predictions("food.jpg", 0.5)


@pytest.mark.parametrize("endpoint", ["object-count", "predictions"])
@pytest.mark.parametrize("file, threshold, message", [
    (IMAGES / "cat.jpg", 1.5, "threshold must be between 0 and 1"),
    (IMAGES / "cat.jpg", "abc", "threshold must be a number"),
    (README, 0.5, "file is not a valid image"),
])
def test_invalid_requests_get_400_with_a_json_error(endpoint, file, threshold, message):
    response = post(endpoint, file, threshold)
    assert response.status_code == 400
    assert message in response.json()["error"]


@pytest.mark.parametrize("endpoint", ["object-count", "predictions"])
def test_missing_file_gets_400(endpoint):
    response = requests.post(f"{BASE_URL}/{endpoint}", data={"threshold": "0.5"}, timeout=TIMEOUT_SECONDS)
    assert response.status_code == 400
    assert "file" in response.json()["error"]
