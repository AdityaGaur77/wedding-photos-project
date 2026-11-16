"""RAW embedded-JPEG extraction tests with synthetic TIFF fixtures."""
import io
import struct

from app import raw as raw_mod
from .conftest import make_image_bytes


def _tiff_of(jpeg_bytes: bytes) -> bytes:
    """Minimal little-endian TIFF with IFD0 containing tags (513, preview offset) and (514, length)."""
    ifd0 = 8
    n = 2
    ifd_size = 2 + n * 12 + 4
    preview_off = ifd0 + ifd_size

    def entry(tag, typ, cnt, value):
        return struct.pack("<HHI I", tag, typ, cnt, value)

    data = bytearray()
    data += b"II*\x00" + struct.pack("<I", ifd0)
    data += struct.pack("<H", n)
    data += entry(513, 4, 1, preview_off)   # JPEGInterchangeFormat
    data += entry(514, 4, 1, len(jpeg_bytes))  # JPEGInterchangeFormatLength
    data += struct.pack("<I", 0)
    data += jpeg_bytes
    return bytes(data)


def test_extract_from_synthetic_tiff(tmp_path):
    jpg = make_image_bytes("outdoor", seed=801)
    path = tmp_path / "fixture.cr2"
    path.write_bytes(_tiff_of(jpg))
    got = raw_mod.extract_embedded_jpeg(str(path))
    assert got == jpg


def test_extract_fallback_byte_scan(tmp_path):
    jpg = make_image_bytes("indoor", seed=802)
    blob = b"\x00" * 512 + jpg + b"\xde\xad\xbe\xef" + b"\xff" * 32
    path = tmp_path / "fixture.nef"
    path.write_bytes(blob)
    got = raw_mod.extract_embedded_jpeg(str(path))
    assert got == jpg


def test_extract_returns_none_when_no_jpeg(tmp_path):
    path = tmp_path / "empty.dng"
    path.write_bytes(b"\x49\x49" + b"\x00" * 2048)
    assert raw_mod.extract_embedded_jpeg(str(path)) is None


def test_is_raw_detection():
    assert raw_mod.is_raw("IMG_4521.CR2")
    assert raw_mod.is_raw("x.dng")
    assert not raw_mod.is_raw("photo.jpg")
