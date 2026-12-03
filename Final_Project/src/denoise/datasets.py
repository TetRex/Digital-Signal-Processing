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


def is_reference_file(path: Path) -> bool:
    """A precomputed pseudo ground truth: ``reference.*``, ``mean.*`` or ``*_mean.*``."""
    stem = path.stem.lower()
    return stem in ("reference", "mean") or stem.endswith("_mean")


def list_real_photos(real_dir: Path) -> tuple[list[Path], dict[str, dict]]:
    """Return ``(single_photos, scenes)``.

    * Image files directly in ``real_dir`` are single photos (no reference).
    * A subfolder ``real_dir/<scene>/`` is a scene of one static subject:
      ``scenes[name] = {"frames": [...], "reference": Path | None}``.
      If it contains a reference file (see :func:`is_reference_file`, e.g. the
      average of many shots supplied with a dataset), every frame is compared
      with it. Without a reference, a scene needs at least two frames (a
      burst); the pseudo ground truth is then the mean of the other frames.

    RAW files are listed only if ``rawpy`` is installed.
    """
    try:
        import rawpy  # noqa: F401

        exts = IMAGE_EXTS | RAW_EXTS
    except ImportError:
        exts = IMAGE_EXTS
    if not real_dir.is_dir():
        return [], {}
    singles = sorted(p for p in real_dir.iterdir() if p.is_file() and p.suffix.lower() in exts)
    scenes = {}
    for sub in sorted(p for p in real_dir.iterdir() if p.is_dir()):
        files = sorted(p for p in sub.iterdir() if p.is_file() and p.suffix.lower() in exts)
        refs = [p for p in files if is_reference_file(p)]
        frames = [p for p in files if not is_reference_file(p)]
        if refs and frames:
            scenes[sub.name] = {"frames": frames, "reference": refs[0]}
        elif len(frames) >= 2:
            scenes[sub.name] = {"frames": frames, "reference": None}
    return singles, scenes


def pseudo_ground_truth(frames: list[np.ndarray], index: int) -> np.ndarray:
    """Leave-one-out burst average: the mean of all frames except ``frames[index]``.

    Averaging N - 1 independent noisy frames reduces the noise standard
    deviation by sqrt(N - 1); leaving the evaluated frame out keeps its noise
    out of the reference (otherwise the reference would be correlated with it).
    """
    if len(frames) < 2:
        raise ValueError("a burst needs at least two frames")
    others = [f for i, f in enumerate(frames) if i != index]
    return np.mean(others, axis=0)


# PolyU real-world noisy images (Xu et al., 2018): 100 crops of 512x512 from
# 40 scenes, 5 cameras, ISO 800-12800. "*_real.JPG" is one in-camera JPEG,
# "*_mean.JPG" the average of many shots of the same static scene.
POLYU_LISTING = "https://api.github.com/repos/csjunxu/PolyU-Real-World-Noisy-Images-Dataset/contents/CroppedImages"
POLYU_RAW = "https://raw.githubusercontent.com/csjunxu/PolyU-Real-World-Noisy-Images-Dataset/master/CroppedImages/"
POLYU_NOTE = """PolyU Real-World Noisy Images Dataset, CroppedImages (downloaded by src/denoise/datasets.py).
Source: https://github.com/csjunxu/PolyU-Real-World-Noisy-Images-Dataset
Citation: Jun Xu, Hui Li, Zhetong Liang, David Zhang, Lei Zhang.
  Real-world Noisy Image Denoising: A New Benchmark. arXiv:1804.02603, 2018.
License: Copyright (c) 2018, The Hong Kong Polytechnic University. Non-commercial use only
  (teaching, academic research). These files are not part of the project repository.
"""


def parse_polyu_name(stem: str) -> dict:
    """``Canon5D2_5_160_3200_chair_11`` -> camera, f-number, shutter 1/x s, ISO, scene, crop index."""
    parts = stem.split("_")
    info = {"camera": parts[0], "iso": None, "subject": None}
    if len(parts) >= 6 and parts[3].isdigit():
        info.update(aperture=parts[1], shutter=f"1/{parts[2]}", iso=int(parts[3]), subject="_".join(parts[4:-1]))
    return info


def download_polyu(real_dir: Path, timeout: float = 30.0) -> int:
    """Download the PolyU cropped pairs into ``real_dir/polyu_<name>/``; return the number of complete scenes."""
    import json
    from concurrent.futures import ThreadPoolExecutor

    real_dir.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(POLYU_LISTING, timeout=timeout) as resp:
        names = [e["name"] for e in json.loads(resp.read()) if e["name"].lower().endswith(".jpg")]

    def fetch(name: str) -> bool:
        stem = name.rsplit("_", 1)[0]
        path = real_dir / f"polyu_{stem}" / name
        if path.exists():
            return True
        path.parent.mkdir(exist_ok=True)
        try:
            with urllib.request.urlopen(POLYU_RAW + name, timeout=timeout) as r:
                payload = r.read()
        except OSError as err:
            print(f"  could not download {name}: {err}")
            return False
        tmp = path.with_suffix(".part")
        tmp.write_bytes(payload)
        tmp.rename(path)
        return True

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(fetch, names))
    (real_dir / "POLYU_SOURCE.txt").write_text(POLYU_NOTE)
    _, scenes = list_real_photos(real_dir)
    return sum(1 for k, v in scenes.items() if k.startswith("polyu_") and v["reference"] is not None)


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
