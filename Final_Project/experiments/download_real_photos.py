"""Download real high-ISO photographs with a pseudo ground truth into data/real/.

Source: PolyU Real-World Noisy Images Dataset (Xu et al., 2018), 100 cropped
512x512 pairs: one in-camera JPEG at ISO 800-12800 ("*_real.JPG") and the
average of many shots of the same static scene ("*_mean.JPG"). The files are
for non-commercial teaching/research use and are not committed (data/real/ is
gitignored). Your own photos can be added next to them (see README).
Without network access the script prints a message and exits normally, so
experiment 04 still runs on whatever is in data/real/.
"""

from __future__ import annotations

from common import REAL_DIR, parse_args  # first: sys.path

from denoise.datasets import download_polyu


def main() -> None:
    parse_args(__doc__)
    print("Downloading the PolyU real-world noisy image pairs into data/real/")
    try:
        n = download_polyu(REAL_DIR)
    except OSError as err:
        print(f"  download failed ({err}); continuing with the photos already in data/real/")
        return
    print(f"  {n} PolyU scenes with a reference image are available")


if __name__ == "__main__":
    main()
