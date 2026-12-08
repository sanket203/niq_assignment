import numpy as np
import pytest
from PIL import Image

from counter.adapters.images import to_rgb

SIZE = (4, 3)


def pixel(image):
    return to_rgb(image).getpixel((0, 0))


def test_rgb_image_is_returned_unchanged():
    image = Image.new('RGB', SIZE, (10, 20, 30))

    assert to_rgb(image) is image


@pytest.mark.parametrize('mode, colour, expected', [
    ('L', 128, (128, 128, 128)),
    ('1', 1, (255, 255, 255)),
    ('CMYK', (0, 0, 0, 0), (255, 255, 255)),
    ('RGBA', (10, 20, 30, 255), (10, 20, 30)),   # opaque: colour kept
    ('LA', (90, 255), (90, 90, 90)),
])
def test_every_mode_becomes_8_bit_rgb(mode, colour, expected):
    converted = to_rgb(Image.new(mode, SIZE, colour))

    assert converted.mode == 'RGB'
    assert converted.size == SIZE
    assert converted.getpixel((0, 0)) == expected


def test_palette_image_becomes_rgb():
    image = Image.new('P', SIZE, 1)
    image.putpalette([0, 0, 0, 200, 0, 0] + [0, 0, 0] * 254)  # entry 1 is (200, 0, 0)

    assert pixel(image) == (200, 0, 0)


@pytest.mark.parametrize('mode, colour', [('RGBA', (0, 0, 0, 0)), ('LA', (0, 0))])
def test_transparent_pixels_become_white_not_black(mode, colour):
    assert pixel(Image.new(mode, SIZE, colour)) == (255, 255, 255)


def test_half_transparent_pixels_are_blended_with_white():
    assert pixel(Image.new('RGBA', SIZE, (0, 0, 0, 128))) == (127, 127, 127)


def test_palette_transparency_becomes_white():
    image = Image.new('P', SIZE, 0)
    image.putpalette([0, 0, 0] * 256)
    image.info['transparency'] = 0

    assert pixel(image) == (255, 255, 255)


@pytest.mark.parametrize('value, expected', [(0, 0), (32768, 128), (65535, 255)])
def test_16_bit_greyscale_is_scaled_not_clipped(value, expected):
    image = Image.fromarray(np.full(SIZE[::-1], value, dtype=np.uint16))  # mode I;16

    assert pixel(image) == (expected, expected, expected)
