"""Clean reference images: Kodak Lossless True Color Image Suite (24 images).

The images are downloaded into ``data/clean/`` on first use (about 15 MB) and
are not stored in the repository. Without network access the loader falls
back to the color photographs bundled with scikit-image (fewer images; this
is reported, never hidden).

Split: the first 8 Kodak images (kodim01..08) are the validation set for
parameter tuning, kodim09..24 (16 images) the test set for the final numbers.
Every image is reduced to a fixed central crop so the full benchmark fits in
the time budget.
"""

from __future__ import annotations

import urllib.request
from pathlib import Path

import numpy as np
from skimage import data as skdata
from skimage import img_as_float, io

KODAK_URL = "https://r0k.us/graphics/kodak/kodak/kodim{:02d}.png"
N_KODAK = 24
N_VALIDATION = 8


def download_kodak(dest: Path, timeout: float = 30.0) -> list[Path]:
    """Download the Kodak images that are missing in ``dest``; return the paths present afterwards."""
    dest.mkdir(parents=True, exist_ok=True)
    paths = []
    for i in range(1, N_KODAK + 1):
        path = dest / f"kodim{i:02d}.png"
        if not path.exists():
            try:
                with urllib.request.urlopen(KODAK_URL.format(i), timeout=timeout) as resp:
                    payload = resp.read()
                tmp = path.with_suffix(".part")
                tmp.write_bytes(payload)
                tmp.rename(path)
            except OSError as err:
                print(f"  could not download kodim{i:02d}.png: {err}")
                continue
        paths.append(path)
    return paths


def center_crop(img: np.ndarray, size: int) -> np.ndarray:
    """Central ``size x size`` crop (the image is returned unchanged if it is smaller)."""
    h, w = img.shape[:2]
    if h < size or w < size:
        return img
    y0, x0 = (h - size) // 2, (w - size) // 2
    return img[y0 : y0 + size, x0 : x0 + size]


def _fallback_images() -> dict[str, np.ndarray]:
    names = ["astronaut", "chelsea", "coffee", "rocket", "immunohistochemistry", "retina", "cat", "logo"]
    images = {}
    for name in names:
        try:
            img = img_as_float(getattr(skdata, name)())
        except Exception:  # some images need an optional download
            continue
        if img.ndim == 3 and img.shape[2] >= 3:
            images[f"skimage_{name}"] = img[..., :3]
    return images


def load_clean_images(clean_dir: Path, crop: int | None = 256) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray], str]:
    """Return ``(validation, test, source)`` dictionaries of RGB float images.

    ``source`` is ``"kodak"`` or ``"skimage-fallback"``.
    """
    paths = download_kodak(clean_dir)
    if len(paths) == N_KODAK:
        images = {p.stem: img_as_float(io.imread(p))[..., :3] for p in sorted(paths)}
        source = "kodak"
        names = sorted(images)
        val_names, test_names = names[:N_VALIDATION], names[N_VALIDATION:]
    else:
        print(f"  Kodak incomplete ({len(paths)}/{N_KODAK} images): using scikit-image fallback images")
        images = _fallback_images()
        source = "skimage-fallback"
        names = sorted(images)
        n_val = max(1, len(names) // 3)
        val_names, test_names = names[:n_val], names[n_val:]
    if crop:
        images = {k: center_crop(v, crop) for k, v in images.items()}
    return {k: images[k] for k in val_names}, {k: images[k] for k in test_names}, source


# ---------------------------------------------------------------------------
# Real photographs in data/real/
# ---------------------------------------------------------------------------

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
RAW_EXTS = {".dng", ".cr2", ".cr3", ".nef", ".arw", ".orf", ".rw2", ".raf"}


def list_real_photos(real_dir: Path) -> tuple[list[Path], dict[str, list[Path]]]:
    """Return ``(single_photos, bursts)``.

    Files directly in ``real_dir`` are single photos. Every subfolder
    ``real_dir/<scene>/`` with at least two images is a burst of one static
    scene. RAW files are listed only if ``rawpy`` is installed.
    """
    try:
        import rawpy  # noqa: F401

        exts = IMAGE_EXTS | RAW_EXTS
    except ImportError:
        exts = IMAGE_EXTS
    if not real_dir.is_dir():
        return [], {}
    singles = sorted(p for p in real_dir.iterdir() if p.is_file() and p.suffix.lower() in exts)
    bursts = {}
    for sub in sorted(p for p in real_dir.iterdir() if p.is_dir()):
        frames = sorted(p for p in sub.iterdir() if p.is_file() and p.suffix.lower() in exts)
        if len(frames) >= 2:
            bursts[sub.name] = frames
    return singles, bursts


def load_photo(path: Path) -> np.ndarray:
    """Load a photo as RGB float 0..1 (8- or 16-bit files; RAW via ``rawpy`` with camera white balance).

    EXIF orientation is applied for JPEG files so that crops match what a viewer shows.
    """
    suffix = path.suffix.lower()
    if suffix in RAW_EXTS:
        import rawpy

        with rawpy.imread(str(path)) as raw:
            rgb = raw.postprocess(use_camera_wb=True, no_auto_bright=True, output_bps=16)
        return rgb.astype(float) / 65535.0
    from PIL import Image, ImageOps

    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        arr = np.asarray(im)
    img = img_as_float(arr)
    if img.ndim == 2:
        img = np.stack([img] * 3, axis=-1)
    return img[..., :3]
