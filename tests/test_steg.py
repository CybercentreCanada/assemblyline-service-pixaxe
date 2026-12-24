import logging
import random
import signal
from contextlib import contextmanager

import pytest
from assemblyline_v4_service.common.result import ResultSection
from PIL import Image

from pixaxe.steg import ImageInfo


class Request:
    file_contents = b""

    def add_supplementary(self, *args, **kwargs):
        pass


class TimedOut(BaseException):
    """Not an Exception, since the steg checks catch and log those."""


@contextmanager
def time_limit(seconds):
    def expire(*_):
        raise TimedOut(f"still running after {seconds}s")

    previous = signal.signal(signal.SIGALRM, expire)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def image_info(tmp_path, mode, size):
    path = str(tmp_path / "image.png")
    channels = {"P": 1, "RGB": 3}[mode]
    picture = Image.frombytes(mode, size, random.Random(0).randbytes(size[0] * size[1] * channels))
    if mode == "P":
        picture.putpalette(bytes(range(256)) * 3)
    picture.save(path)
    return ImageInfo(path, Request(), ResultSection("steg"), str(tmp_path), logging.getLogger())


# Images under 157 values (pixels * channels) used to get a chunk of 0
@pytest.mark.parametrize(
    "mode, size",
    [("P", (14, 8)), ("P", (11, 11)), ("P", (12, 12)), ("P", (13, 12)), ("RGB", (6, 6)), ("RGB", (7, 7))],
)
def test_tiny_images_finish(tmp_path, mode, size):
    info = image_info(tmp_path, mode, size)
    with time_limit(20):
        info.decloak()
    titles = [s.title_text for s in info.result.subsections[0].subsections]
    assert "LSB Average Value Analysis.\t" in titles
    assert info.chunk == 128


@pytest.mark.parametrize("size, chunk", [((157, 1), 1), ((16, 16), 1), ((300, 300), 576)])
def test_larger_images_keep_their_chunk(tmp_path, size, chunk):
    assert image_info(tmp_path, "P", size).chunk == chunk
