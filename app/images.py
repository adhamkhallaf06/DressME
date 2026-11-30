import io
import uuid

from PIL import Image, ImageOps, UnidentifiedImageError

from . import config

MAX_SIDE = 1024


class BadImage(ValueError):
    pass


def normalize(raw: bytes) -> bytes:
    """Fix phone rotation, convert to RGB, shrink to MAX_SIDE, return JPEG bytes."""
    try:
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img)
    except (UnidentifiedImageError, OSError) as e:
        raise BadImage("Unsupported or corrupt image (use JPEG, PNG or WebP)") from e
    img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=85)
    return out.getvalue()


def save(jpeg: bytes) -> str:
    filename = f"{uuid.uuid4().hex}.jpg"
    (config.UPLOAD_DIR / filename).write_bytes(jpeg)
    return filename


def remove(filename: str) -> None:
    (config.UPLOAD_DIR / filename).unlink(missing_ok=True)
