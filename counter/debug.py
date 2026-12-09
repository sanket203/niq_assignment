import os
from pathlib import Path

from PIL import ImageDraw, ImageFont

FONT_FILE = Path(__file__).parent / "resources" / "arial.ttf"  # works from any working directory


def draw(predictions, image, image_name):
    """Draw each prediction's box and label on the image and save it as tmp/debug/<image_name>.

    In: predictions, PIL image (drawn on in place), file name. Out: none.
    """
    draw_image = ImageDraw.Draw(image, "RGBA")

    image_width, image_height = image.size

    font = ImageFont.truetype(str(FONT_FILE), 20)
    i = 0
    for prediction in predictions:
        box = prediction.box
        draw_image.rectangle(
            [(box.xmin * image_width, box.ymin * image_height),
             (box.xmax * image_width, box.ymax * image_height)],
            outline='red')
        class_name = prediction.class_name
        draw_image.text(
            (box.xmin * image_width, box.ymin * image_height - font.getlength(class_name)),
            f"{class_name}: {prediction.score}", font=font, fill='black')
        i += 1
    os.makedirs('tmp/debug', exist_ok=True)
    image.save(f"tmp/debug/{image_name}", "JPEG")
