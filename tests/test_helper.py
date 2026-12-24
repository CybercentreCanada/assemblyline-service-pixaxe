import random
import re
import signal
from contextlib import contextmanager

import pytest

from pixaxe import helper
from pixaxe.helper import find_additional_content

GIF = b"GIF89a" + b"h" * 20 + b"\x2c" + b"p" * 30
JPEG = b"\xff\xd8" + b"h" * 20 + b"\xff\xdb" + b"q" * 10 + b"\xff\xda" + b"p" * 30
PNG = b"\x89PNG" + b"h" * 20
WHOLE = {
    "gif": GIF + b"\x00\x3b",
    "jpeg": JPEG + b"\xff\xd9",
    "png": PNG + b"IEND\xaeB`\x82",
}


class TimedOut(BaseException):
    pass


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


@pytest.mark.parametrize("image", WHOLE.values(), ids=WHOLE)
def test_appended_content(image):
    assert find_additional_content(image) is None
    assert find_additional_content(image + b"A" * 15) is None
    assert find_additional_content(image + b"A" * 16) == b"A" * 16
    assert find_additional_content(image + b"A" * 16 + b"\x00" * 50) == b"A" * 16


@pytest.mark.parametrize("image", [GIF, JPEG, PNG], ids=WHOLE)
@pytest.mark.parametrize("fill", [b"\x2c", b"\xff\xdb\xff\xda", b"\x00", b"A"])
def test_missing_trailer_is_fast(image, fill):
    data = image + fill * (100_000 // len(fill))
    with time_limit(10):
        assert find_additional_content(data) is None


@pytest.mark.parametrize("image", WHOLE.values(), ids=WHOLE)
def test_large_appended_content_is_fast(image):
    payload = b"\x2c" * 100_000 + b"\x00" * 100_000 + b"A"
    with time_limit(10):
        assert find_additional_content(image + payload) == payload


def previous_find_additional_content(data):
    """find_additional_content before the patterns were made linear, as a reference."""
    PAT_FILEMARKERS = {
        "bmp": (b"\x42\x4d", None, helper.bmp_dump),
        "gif": (b"\x47\x49\x46\x38.\x61.{19,}\x2c.{9,}", b"\x00\x3b", None),
        "jpeg": (b"\xff\xd8.{16,}\xff\xdb.{3,}\xff\xda.{13,}", b"\xff\xd9", None),
        "jpeg2000": (b"\x00\x00\x00\x0c\x6a\x50\x20\x20\x0d\x0a", None, helper.jpg2_dump),
        "png": (b"\x89\x50\x4e\x47", b"\x49\x45\x4e\x44.{4}", None),
    }
    for _, tinfo in iter(PAT_FILEMARKERS.items()):
        img_match = re.match(re.compile(tinfo[0] + b".+" + (tinfo[1] or b""), re.DOTALL), data)
        if img_match:
            img_data = img_match.group()
            if tinfo[2] is not None:
                img_data = tinfo[2](img_data)
            leftovers = re.sub(b"[\x00]*$", b"", data.replace(img_data, b""))
            if len(leftovers) > 15:
                return leftovers
    return


TOKENS = [b"\x2c", b"\x00", b"\x3b", b"\x00\x3b", b"\xff\xdb", b"\xff\xda", b"\xff\xd9"]
TOKENS += [b"IEND", b"\n", b"x", b"xxxx", b"x" * 9, b"x" * 16, b"\xff"]
HEADERS = [b"GIF89a", b"GIF8\na", b"\xff\xd8", b"\x89PNG", b"BM", b"GIF", b""]


def test_matches_previous_patterns():
    """Same answer as the previous patterns on inputs small enough for them to finish."""
    rng = random.Random(0)
    found = 0
    for _ in range(40_000):
        data = rng.choice(HEADERS) + b"".join(rng.choices(TOKENS, k=rng.randrange(25)))
        expected = previous_find_additional_content(data)
        assert find_additional_content(data) == expected, data
        found += expected is not None
    assert found > 1000
