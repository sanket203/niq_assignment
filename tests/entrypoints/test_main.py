from pathlib import Path

import pytest

from counter.entrypoints.main import main

IMAGES = Path(__file__).parents[2] / 'resources' / 'images'
CAT_IMAGE = str(IMAGES / 'cat.jpg')


@pytest.fixture(autouse=True)
def dev_config(monkeypatch):
    monkeypatch.setenv('ENV', 'dev')
    monkeypatch.delenv('OBJECT_DETECTOR', raising=False)
    monkeypatch.delenv('COUNT_REPO', raising=False)
    monkeypatch.setenv('DEBUG', 'false')  # no debug images from these tests


def run(capsys, *argv):
    """Run the CLI; return (exit code, stdout, stderr)."""
    try:
        code = main(list(argv))
    except SystemExit as exit_:
        code = exit_.code
    out, err = capsys.readouterr()
    return code, out, err


def test_prints_counts_for_a_valid_image(capsys):
    code, out, err = run(capsys, CAT_IMAGE, '0.9')

    assert code == 0
    assert "current_objects=[ObjectCount(object_class='cat', count=1)]" in out
    assert err == ''


@pytest.mark.parametrize('threshold', ['0', '1'])
def test_accepts_threshold_bounds(capsys, threshold):
    code, _, _ = run(capsys, CAT_IMAGE, threshold)

    assert code == 0


@pytest.mark.parametrize('threshold, message', [
    ('abc', "threshold must be a number, got 'abc'"),
    ('5', "threshold must be between 0 and 1, got '5'"),
    ('-0.1', "threshold must be between 0 and 1, got '-0.1'"),
    ('nan', "threshold must be between 0 and 1, got 'nan'"),
])
def test_rejects_invalid_threshold(capsys, threshold, message):
    code, out, err = run(capsys, CAT_IMAGE, threshold)

    assert code == 2
    assert message in err
    assert out == ''


@pytest.mark.parametrize('argv', [[], [CAT_IMAGE]])
def test_rejects_missing_arguments(capsys, argv):
    code, _, err = run(capsys, *argv)

    assert code == 2
    assert 'usage:' in err


def test_rejects_missing_file(capsys, tmp_path):
    missing = tmp_path / 'nope.jpg'

    code, _, err = run(capsys, str(missing), '0.5')

    assert code == 2
    assert f"cannot read image '{missing}': No such file or directory" in err


def test_rejects_file_that_is_not_an_image(capsys, tmp_path):
    not_an_image = tmp_path / 'notes.jpg'
    not_an_image.write_text('not an image')

    code, _, err = run(capsys, str(not_an_image), '0.5')

    assert code == 2
    assert 'file is not a valid image' in err


def test_reports_configuration_error_without_traceback(capsys, monkeypatch):
    monkeypatch.setenv('ENV', 'staging')

    code, out, err = run(capsys, CAT_IMAGE, '0.5')

    assert code == 1
    assert err.strip().endswith(
        "ERROR counter.entrypoints.main: configuration error: Unknown ENV 'staging'. Expected one of: dev, prod")
    assert 'Traceback' not in err
    assert out == ''


def test_reports_invalid_log_level_as_configuration_error(capsys, monkeypatch):
    monkeypatch.setenv('LOG_LEVEL', 'loud')

    code, out, err = run(capsys, CAT_IMAGE, '0.5')

    assert code == 1
    assert "configuration error: Unknown LOG_LEVEL 'LOUD'" in err
    assert out == ''


def test_debug_log_level_logs_the_steps_to_stderr_only(capsys, monkeypatch):
    monkeypatch.setenv('LOG_LEVEL', 'debug')

    code, out, err = run(capsys, CAT_IMAGE, '0.9')

    assert code == 0
    assert "DEBUG counter.domain.actions: 1 of 1 predictions scored at or above 0.9" in err
    assert out.startswith('CountResponse(')


def test_reports_detector_failure_without_traceback(capsys, monkeypatch):
    from counter.adapters.object_detector import FakeObjectDetector
    from counter.domain.ports import ObjectDetectorError

    def failing_predict(self, image):
        raise ObjectDetectorError("TF Serving did not answer within 10.0 s")
    monkeypatch.setattr(FakeObjectDetector, 'predict', failing_predict)

    code, out, err = run(capsys, CAT_IMAGE, '0.5')

    assert code == 1
    assert err.strip().endswith(
        "ERROR counter.entrypoints.main: object detector error: TF Serving did not answer within 10.0 s")
    assert 'Traceback' not in err
    assert out == ''
