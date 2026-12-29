"""The size of a picture in pixels, read from its first bytes. Nothing opens it for that.

A few hundred kB can hold a picture that needs several GB once it is open. So `opener.py` looks at the size before Claude
gets one.
"""

from typing import Literal

MOST_PIXELS = 50_000_000  # A photo of a good camera has fewer. ffmpeg has the same limit in `opener.py`.
NO_SIZE = {0x01, *range(0xD0, 0xD9)}  # Marks of a JPEG that have no length after them.
FRAMES = {*range(0xC0, 0xD0)} - {0xC4, 0xC8, 0xCC}  # The marks before the size of the picture.


def size_of(content: bytes) -> tuple[int, int] | None:
    """Width and height of a PNG, a JPEG or a WebP. None if it doesn't say so where it must."""
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        size = _numbers(content, 16, 4, "big") if content[12:16] == b"IHDR" else None
    elif content.startswith(b"\xff\xd8"):
        size = _of_jpeg(content)
    else:
        size = _of_webp(content)
    return size if size and min(size) > 0 else None


def is_small_enough(content: bytes) -> bool:
    size = size_of(content)
    return size is not None and size[0] * size[1] <= MOST_PIXELS


def _numbers(content: bytes, place: int, each: int, order: Literal["big", "little"]) -> tuple[int, int] | None:
    """Two numbers of so many bytes, one after the other."""
    if len(content) < place + 2 * each:
        return None
    first, second = content[place : place + each], content[place + each : place + 2 * each]
    return int.from_bytes(first, order), int.from_bytes(second, order)


def _of_jpeg(content: bytes) -> tuple[int, int] | None:
    place = 2
    while place + 4 <= len(content) and content[place] == 0xFF:
        mark = content[place + 1]
        if mark == 0xFF:  # Any number of these can come before a mark.
            place += 1
        elif mark in FRAMES:
            size = _numbers(content, place + 5, 2, "big")
            return (size[1], size[0]) if size else None  # The height comes first.
        elif mark in NO_SIZE:
            place += 2
        else:
            place += 2 + int.from_bytes(content[place + 2 : place + 4])
    return None


def _of_webp(content: bytes) -> tuple[int, int] | None:
    kind = content[12:16]
    if content[:4] != b"RIFF" or content[8:12] != b"WEBP":
        return None
    if kind == b"VP8X" and (size := _numbers(content, 24, 3, "little")):
        return size[0] + 1, size[1] + 1
    if kind == b"VP8L" and content[20:21] == b"\x2f" and len(content) >= 25:
        bits = int.from_bytes(content[21:25], "little")
        return (bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1
    if kind == b"VP8 " and content[23:26] == b"\x9d\x01\x2a" and (size := _numbers(content, 26, 2, "little")):
        return size[0] & 0x3FFF, size[1] & 0x3FFF
    return None
