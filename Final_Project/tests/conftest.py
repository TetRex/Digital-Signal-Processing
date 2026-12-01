import numpy as np
import pytest
from skimage import data, img_as_float


@pytest.fixture(scope="session")
def gray_image() -> np.ndarray:
    """512x512 grayscale test image on the 0..1 scale."""
    return img_as_float(data.camera())


@pytest.fixture(scope="session")
def color_image() -> np.ndarray:
    """256x256 RGB crop on the 0..1 scale."""
    return img_as_float(data.astronaut())[:256, 128:384]
