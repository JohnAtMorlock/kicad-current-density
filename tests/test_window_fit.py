import pytest

pytest.importorskip("wx")

from kicad_current_density.viewer import fitted_frame_size, DEFAULT_FRAME_SIZE


def test_small_screen_1000px():
    assert fitted_frame_size(DEFAULT_FRAME_SIZE, (1600, 1000), (8, 40)) == (1592, 960)


def test_large_screen_keeps_default():
    assert fitted_frame_size(DEFAULT_FRAME_SIZE, (2560, 1400), (8, 40)) == (1600, 1000)
