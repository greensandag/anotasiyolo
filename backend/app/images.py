"""Membaca, memeriksa, dan menyimpan file gambar."""

import hashlib
import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image as Pillow
from PIL import ImageOps

from .quality import Quality, measure

# Citra satelit sering melewati batas bawaan Pillow (sekitar 179 megapiksel).
Pillow.MAX_IMAGE_PIXELS = 500_000_000

EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
# MPO adalah JPEG dari ponsel yang menyimpan gambar tambahan di belakangnya.
SUFFIX_BY_FORMAT = {
    "JPEG": ".jpg", "MPO": ".jpg", "PNG": ".png", "WEBP": ".webp", "BMP": ".bmp", "TIFF": ".tif",
}
EIGHT_BIT_MODES = {"1", "L", "LA", "P", "PA", "RGB", "RGBA", "RGBX", "CMYK", "YCbCr"}
THUMBNAIL_SIZE = (360, 360)
EXIF_ORIENTATION = 0x0112
TIFF_BITS_PER_SAMPLE = 258


class ImageRejected(Exception):
    """Gambar tidak bisa dipakai; pesannya ditampilkan ke pengguna."""


@dataclass
class PreparedImage:
    content: bytes
    suffix: str
    sha256: str
    width: int
    height: int
    rotated: bool
    thumbnail: bytes
    quality: Quality


def _as_rgb(image: Pillow.Image) -> Pillow.Image:
    if image.mode in ("LA", "PA", "RGBA") or "transparency" in image.info:
        image = image.convert("RGBA")
        background = Pillow.new("RGBA", image.size, "white")
        return Pillow.alpha_composite(background, image).convert("RGB")
    return image.convert("RGB")


def as_gray(image: Pillow.Image) -> np.ndarray:
    return np.asarray(_as_rgb(image).convert("L"))


def _encode(image: Pillow.Image, image_format: str) -> bytes:
    output = io.BytesIO()
    options: dict = {}
    if image_format == "JPEG":
        options = {"quality": 95, "subsampling": 0}
    elif image_format == "WEBP":
        options = {"lossless": True}
    image.save(output, image_format, icc_profile=image.info.get("icc_profile"), **options)
    return output.getvalue()


def prepare(content: bytes) -> PreparedImage:
    try:
        with Pillow.open(io.BytesIO(content)) as image:
            suffix = SUFFIX_BY_FORMAT.get(image.format or "")
            if suffix is None:
                raise ImageRejected(f"Format {image.format} tidak didukung")
            if image.format != "MPO" and getattr(image, "n_frames", 1) > 1:
                raise ImageRejected("File berisi beberapa halaman atau animasi")
            bits = getattr(image, "tag_v2", {}).get(TIFF_BITS_PER_SAMPLE, (8,))
            bits = bits if isinstance(bits, tuple) else (bits,)
            if image.mode not in EIGHT_BIT_MODES or max(bits) > 8:
                raise ImageRejected("Hanya gambar 8-bit yang didukung")
            image.load()
            rotated = image.getexif().get(EXIF_ORIENTATION, 1) not in (0, 1)
            stored = content
            if rotated:
                # Piksel diputar sungguhan. Dengan begitu label tetap tepat di pustaka
                # yang mengabaikan EXIF.
                image_format = "JPEG" if image.format == "MPO" else image.format
                image = ImageOps.exif_transpose(image)
                stored = _encode(image, image_format)
            width, height = image.size
            quality = measure(as_gray(image))
            preview = image.copy()
            preview.thumbnail(THUMBNAIL_SIZE)
            thumbnail = io.BytesIO()
            _as_rgb(preview).save(thumbnail, "JPEG", quality=82)
    except ImageRejected:
        raise
    except Pillow.DecompressionBombError as error:
        raise ImageRejected("Gambar terlalu besar") from error
    except Exception as error:  # Pillow melempar banyak jenis galat untuk file rusak
        raise ImageRejected("File rusak atau bukan gambar") from error
    return PreparedImage(
        content=stored,
        suffix=suffix,
        sha256=hashlib.sha256(content).hexdigest(),
        width=width,
        height=height,
        rotated=rotated,
        thumbnail=thumbnail.getvalue(),
        quality=quality,
    )


def browser_copy(path: Path) -> Path:
    """Browser tidak bisa menampilkan TIFF, jadi sediakan salinan PNG sekali saja."""
    if path.suffix != ".tif":
        return path
    preview = path.with_suffix(".preview.png")
    if not preview.exists():
        temporary = preview.with_suffix(".tmp")
        with Pillow.open(path) as image:
            _as_rgb(image).save(temporary, "PNG", compress_level=1)
        temporary.replace(preview)
    return preview
