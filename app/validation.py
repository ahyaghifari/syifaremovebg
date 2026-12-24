import io
import os
import warnings

from PIL import Image

from app import config

# Pillow's own decompression-bomb guard, set a bit above our own limit.
Image.MAX_IMAGE_PIXELS = config.MAX_PIXELS * 2


class ValidationError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def validate_upload(filename: str | None, content_type: str | None, data: bytes) -> None:
    # Only the extension of the base name is looked at; the name is never used as a path.
    ext = os.path.splitext(os.path.basename(filename or ""))[1].lower()
    if ext not in config.ALLOWED_EXTENSIONS:
        raise ValidationError("Format file tidak didukung. Gunakan JPG, JPEG, PNG, atau WEBP.", 415)
    if (content_type or "").lower() not in config.ALLOWED_MIME:
        raise ValidationError("Tipe MIME tidak didukung. Gunakan JPG, JPEG, PNG, atau WEBP.", 415)
    if not data:
        raise ValidationError("File kosong.")
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise ValidationError(f"Ukuran file melebihi {config.MAX_UPLOAD_MB:g} MB.", 413)

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as img:
                fmt, (w, h) = img.format, img.size
                img.verify()  # structural check
            with Image.open(io.BytesIO(data)) as img:
                img.load()  # full decode catches truncated/corrupt pixel data
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ValidationError("Resolusi gambar terlalu besar.", 413)
    except Exception:
        raise ValidationError("File gambar rusak atau tidak dapat dibaca.")

    if fmt not in config.ALLOWED_FORMATS:
        raise ValidationError("Isi file bukan JPG, PNG, atau WEBP yang valid.", 415)
    if min(w, h) < config.MIN_SIDE:
        raise ValidationError(f"Resolusi gambar terlalu kecil (minimal {config.MIN_SIDE}px).")
    if max(w, h) > config.MAX_SIDE or w * h > config.MAX_PIXELS:
        raise ValidationError(
            f"Resolusi gambar terlalu besar (maks {config.MAX_SIDE}px per sisi, {config.MAX_PIXELS // 1_000_000} MP).", 413
        )
