"""El logo de Nova: una «N» de cristal con los cuatro líquidos."""

from __future__ import annotations


def draw():
    """Imagen de 256×256 para el icono del .exe y el de junto al reloj."""
    from PIL import Image, ImageDraw

    mask = Image.new("L", (256, 256), 0)
    pen = ImageDraw.Draw(mask)
    for line in ((72, 196, 72, 60), (72, 60, 184, 196), (184, 196, 184, 60)):
        pen.line(line, fill=255, width=46)
    for x, y in ((72, 196), (72, 60), (184, 196), (184, 60)):
        pen.ellipse((x - 23, y - 23, x + 23, y + 23), fill=255)
    liquid = Image.new("RGBA", (256, 256))
    paint = ImageDraw.Draw(liquid)
    for top, color in ((0, (56, 189, 248)), (91, (146, 84, 44)), (128, (255, 90, 31)), (165, (233, 196, 106))):
        paint.rectangle((0, top, 256, 256), fill=(*color, 255))
    image = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    ImageDraw.Draw(image).rounded_rectangle((4, 4, 252, 252), radius=56, fill=(9, 11, 28, 255))
    image.paste(liquid, (0, 0), mask)
    return image
