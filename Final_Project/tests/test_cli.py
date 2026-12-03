import numpy as np
from PIL import Image

from denoise.__main__ import main


def test_cli_writes_denoised_png(tmp_path):
    rng = np.random.default_rng(0)
    img = np.clip(0.5 + rng.normal(0, 0.05, (64, 64, 3)), 0, 1)
    src = tmp_path / "noisy.png"
    Image.fromarray(np.uint8(img * 255)).save(src)
    for mode in ["ycbcr", "rgb"]:
        out = tmp_path / f"out_{mode}.png"
        assert main([str(src), "--method", "gaussian", "--mode", mode, "-o", str(out)]) == 0
        res = np.asarray(Image.open(out), dtype=float) / 255
        assert res.shape == img.shape
        assert res.std() < img.std()  # noise reduced on a flat gray image
