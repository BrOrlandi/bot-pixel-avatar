"""Local sprite animation. Keep a dedicated transparent palette index."""

from PIL import Image


def eye_boxes(value, size):
    """Parse two x,y,width,height rectangles in final sprite pixels."""
    boxes = []
    for item in value.split(":"):
        x, y, w, h = map(int, item.split(","))
        if min(x, y) < 1 or min(w, h) < 2 or x + w >= size[0] or y + h >= size[1]:
            raise ValueError("Eye boxes must fit inside the sprite with a one-pixel border.")
        boxes.append((x, y, x + w, y + h))
    if len(boxes) != 2:
        raise ValueError("Supply two eye boxes separated by a colon.")
    return boxes


def frames(sprite, eyes):
    if not eyes:
        # Leave room for motion even on tightly cropped icons.
        w, h = sprite.size
        step = max(1, h // 128)
        scale = (h - 4 * step) / h
        tile = sprite.resize((max(1, round(w * scale)), h - 4 * step), Image.Resampling.NEAREST)
        for offset, delay in [(2, 980), (1, 160), (0, 350), (1, 160),
                              (2, 320), (3, 160), (4, 350), (3, 160)]:
            frame = Image.new("RGBA", sprite.size)
            frame.paste(tile, ((w - tile.width) // 2, step * offset))
            yield frame, delay
        return

    boxes = eye_boxes(eyes, sprite.size)
    # Sample visor pixels directly beside each eye to close the lids.
    for fraction, shift, delay in [(1, 0, 2300), (.55, 0, 50), (.13, 0, 100),
                                   (.6, 0, 60), (1, 0, 1300), (1, .08, 90),
                                   (1, .16, 820), (1, .08, 90)]:
        frame = sprite.copy()
        for box in boxes:
            x, y, right, bottom = box
            w, h = right - x, bottom - y
            height = max(1, round(h * fraction))
            dx = round(w * shift)
            strip = sprite.crop((x - 1, y, x, bottom))
            frame.paste(strip.resize((w, h)), (x, y))
            eye = sprite.crop(box).resize((w, height), Image.Resampling.NEAREST)
            frame.paste(eye.crop((0, 0, w - dx, height)), (x + dx, y + (h - height) // 2))
        yield frame, delay


def save_gif(sprite, path, eyes=""):
    sprite = sprite.convert("RGBA")
    if min(sprite.size) < 8:
        raise ValueError("Animation requires at least 8 pixels on each side.")
    palette = sprite.convert("RGB").quantize(colors=255)
    images, delays = [], []
    for frame, delay in frames(sprite, eyes):
        indexed = frame.convert("RGB").quantize(palette=palette, dither=Image.Dither.NONE)
        indexed.paste(255, mask=frame.getchannel("A").point(lambda a: 255 if a < 128 else 0))
        images.append(indexed)
        delays.append(delay)
    images[0].save(path, format="GIF", save_all=True, append_images=images[1:],
                   duration=delays, disposal=1 if eyes else 2, transparency=255, background=255,
                   loop=0, optimize=False)
