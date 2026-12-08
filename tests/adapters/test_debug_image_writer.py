from io import BytesIO
from pathlib import Path

from PIL import Image

from counter.adapters.debug_image_writer import PillowDebugImageWriter
from counter.domain.models import Box, Prediction

CAT_IMAGE = Path(__file__).parents[2] / 'resources' / 'images' / 'cat.jpg'


def test_writes_annotated_jpeg_under_tmp_debug_and_rewinds_the_image(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # starts without tmp/: the folder must be created
    image = BytesIO(CAT_IMAGE.read_bytes())
    image.read()  # as after the detector has consumed it

    PillowDebugImageWriter().write(image, [Prediction('cat', 0.99, Box(0.1, 0.1, 0.5, 0.5))], 'all.jpg')

    saved = tmp_path / 'tmp' / 'debug' / 'all.jpg'
    with Image.open(saved) as written, Image.open(CAT_IMAGE) as original:
        assert written.format == 'JPEG'
        assert written.size == original.size
    assert image.tell() == 0
