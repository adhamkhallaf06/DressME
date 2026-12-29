import io
import logging
import threading
import uuid

from PIL import Image, ImageOps, UnidentifiedImageError

from . import config

MAX_SIDE = 1024
PADDING = 0.08  # white margin around the cut-out piece, as a share of its longer side

log = logging.getLogger(__name__)


class BadImage(ValueError):
    pass


def _to_jpeg(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=88)
    return out.getvalue()


def normalize(raw: bytes) -> bytes:
    """Fix phone rotation, convert to RGB, shrink to MAX_SIDE, return JPEG bytes."""
    try:
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img)
    except (UnidentifiedImageError, OSError) as e:
        raise BadImage("Unsupported or corrupt image (use JPEG, PNG or WebP)") from e
    img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    return _to_jpeg(img)


# --- background removal -------------------------------------------------------

_session = None
_session_lock = threading.Lock()


def _rembg_session():
    """Load the cut-out model once (first use downloads it to ~/.u2net)."""
    global _session
    with _session_lock:
        if _session is None:
            from rembg import new_session
            _session = new_session(config.BG_MODEL)
    return _session


def warmup() -> None:
    """Preload the background-removal model so the first upload doesn't stall."""
    if not config.REMOVE_BG:
        return
    try:
        _rembg_session()
    except Exception:
        log.exception("Background-removal warmup failed")


def _cutout(img: Image.Image) -> Image.Image:
    """Return the piece as RGBA with a transparent background."""
    from rembg import remove as rembg_remove
    return rembg_remove(img, session=_rembg_session(), post_process_mask=True)


def place_on_white(cut: Image.Image) -> Image.Image | None:
    """Crop to the piece, center it on a padded white square. None if nothing was found."""
    alpha = cut.getchannel("A").point(lambda a: 255 if a > 16 else 0)
    box = alpha.getbbox()
    if not box:
        return None
    piece = cut.crop(box)
    w, h = piece.size
    if w * h < 0.02 * cut.width * cut.height:  # a speck, not a garment
        return None
    side = int(max(w, h) * (1 + 2 * PADDING))
    canvas = Image.new("RGB", (side, side), "white")
    canvas.paste(piece, ((side - w) // 2, (side - h) // 2), piece)
    canvas.thumbnail((MAX_SIDE, MAX_SIDE))
    return canvas


def white_background(jpeg: bytes) -> bytes:
    """Swap the photo's background for plain white. Falls back to the original on any failure."""
    if not config.REMOVE_BG:
        return jpeg
    try:
        img = Image.open(io.BytesIO(jpeg)).convert("RGB")
        result = place_on_white(_cutout(img).convert("RGBA"))
    except Exception:  # model missing, download failed, odd image: keep the photo as-is
        log.exception("Background removal failed; keeping the original photo")
        return jpeg
    return _to_jpeg(result) if result else jpeg


# --- storage -----------------------------------------------------------------

def _originals_dir():
    d = config.DATA_DIR / "originals"
    d.mkdir(parents=True, exist_ok=True)
    return d


def save(jpeg: bytes) -> str:
    filename = f"{uuid.uuid4().hex}.jpg"
    (config.UPLOAD_DIR / filename).write_bytes(jpeg)
    return filename


def save_with_original(normalized: bytes, cleaned: bytes) -> tuple[str, bool]:
    """Save the display image and keep the normalized original if background removal changed it."""
    filename = save(cleaned)
    has_orig = cleaned != normalized
    if has_orig:
        (_originals_dir() / filename).write_bytes(normalized)
    return filename, has_orig


def revert_to_original(old_filename: str) -> str | None:
    """Restore the pre-cutout photo under a fresh filename; returns None if no original exists."""
    orig_path = _originals_dir() / old_filename
    if not orig_path.exists():
        return None
    new_filename = save(orig_path.read_bytes())
    remove(old_filename)
    return new_filename


def remove(filename: str) -> None:
    (config.UPLOAD_DIR / filename).unlink(missing_ok=True)
    (config.DATA_DIR / "originals" / filename).unlink(missing_ok=True)
