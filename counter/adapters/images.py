"""Image helpers shared by the adapters that decode images with Pillow."""
from PIL import Image

BACKGROUND = (255, 255, 255)  # what transparent pixels become


def to_rgb(image: Image.Image) -> Image.Image:
    """Return the image as 8-bit RGB, whatever its mode (greyscale, palette, CMYK, 16-bit, ...).

    Transparent images are laid over a white background first. Dropping the alpha channel instead
    would expose whatever colour the transparent pixels happen to store, often black.

    In: PIL image in any mode. Out: PIL image in mode 'RGB' (the same object if it already is).
    """
    if image.mode == 'RGB':
        return image
    if image.mode in ('RGBA', 'LA', 'PA') or 'transparency' in image.info:
        rgba = image.convert('RGBA')
        background = Image.new('RGBA', rgba.size, BACKGROUND + (255,))
        return Image.alpha_composite(background, rgba).convert('RGB')
    if image.mode.startswith('I;16') or image.mode in ('I', 'F'):
        # 16/32-bit greyscale: scale to 8 bits first; a plain convert would clip everything above 255.
        return image.point(lambda value: value / 256).convert('L').convert('RGB')
    return image.convert('RGB')
