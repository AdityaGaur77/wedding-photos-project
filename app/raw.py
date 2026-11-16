"""Minimal RAW (CR2/NEF/ARW/DNG) support — extracts the embedded JPEG preview.

No external libraries. Walks the TIFF IFD chain (works for CR2/NEF/ARW/DNG),
picks the largest JPEGInterchangeFormat preview; falls back to a byte scan for
JPEG SOI/EOI markers when the TIFF tags are absent (some DNG files).
"""
import os
import struct

TYPE_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}


def _parse_ifd(data: bytes, offset: int, endian: str):
    if offset + 2 > len(data):
        raise struct.error("IFD offset out of range")
    count = struct.unpack_from(endian + "H", data, offset)[0]
    entries_off = offset + 2
    entries = []
    for i in range(count):
        e_off = entries_off + i * 12
        if e_off + 12 > len(data):
            raise struct.error("IFD entry out of range")
        tag, typ, cnt = struct.unpack_from(endian + "H H I", data, e_off)
        size = TYPE_SIZES.get(typ, 1) * cnt
        val_off = struct.unpack_from(endian + "I", data, e_off + 8)[0]
        entries.append((tag, typ, cnt, e_off + 8 if size <= 4 else val_off))
    next_ifd = struct.unpack_from(endian + "I", data, entries_off + count * 12)[0] \
        if entries_off + count * 12 + 4 <= len(data) else 0
    return entries, next_ifd


def _scan_largest_jpeg(data: bytes):
    best = None
    i = 0
    while True:
        s = data.find(b"\xff\xd8\xff", i)
        if s == -1:
            break
        e = data.find(b"\xff\xd9", s + 3)
        if e == -1:
            break
        seg = e + 2 - s
        if seg > 10_000 and (best is None or seg > best[1] - best[0]):
            best = (s, e + 2)
        i = e + 2
    return data[best[0]:best[1]] if best else None


def extract_embedded_jpeg(path: str) -> bytes | None:
    with open(path, "rb") as f:
        data = f.read()
    head = data[:8]
    endian = "<" if head[:2] == b"II" else (">" if head[:2] == b"MM" else None)
    candidates = []
    if endian:
        magic = struct.unpack_from(endian + "H", data, 2)[0]
        if magic == 42:
            ifd0 = struct.unpack_from(endian + "I", data, 4)[0]
            stack, visited, depth = [ifd0], set(), 0
            while stack and depth < 8:
                depth += 1
                off = stack.pop()
                if off in visited or off == 0 or off >= len(data):
                    continue
                visited.add(off)
                try:
                    entries, next_ifd = _parse_ifd(data, off, endian)
                except (struct.error, ValueError):
                    continue
                preview, subifds = {}, []
                for tag, typ, cnt, voff in entries:
                    try:
                        if tag == 513:  # JPEGInterchangeFormat
                            preview["off"] = (struct.unpack_from(endian + "I", data, voff)[0]
                                              if typ == 4 else
                                              struct.unpack_from(endian + "H", data, voff)[0])
                        elif tag == 514:  # JPEGInterchangeFormatLength
                            preview["len"] = (struct.unpack_from(endian + "I", data, voff)[0]
                                              if typ == 4 else
                                              struct.unpack_from(endian + "H", data, voff)[0])
                        elif tag == 330:  # SubIFD
                            base = struct.unpack_from(endian + "I", data, voff)[0]
                            for k in range(cnt if cnt == 1 else min(cnt, 8)):
                                subifds.append(base if cnt == 1
                                               else struct.unpack_from(endian + "I", data, base + k * 4)[0])
                        elif tag == 34665:  # Exif IFD
                            subifds.append(struct.unpack_from(endian + "I", data, voff)[0])
                    except struct.error:
                        pass
                if preview.get("off") and preview.get("len", 0) > 10_000:
                    candidates.append((preview["off"], preview["len"]))
                stack.extend(subifds)
                if next_ifd:
                    stack.append(next_ifd)
    candidates = [(o, l) for o, l in candidates if o >= 0 and o + l <= len(data)]
    if candidates:
        off, length = max(candidates, key=lambda x: x[1])
        chunk = data[off:off + length]
        if chunk[:2] == b"\xff\xd8":
            return chunk
    return _scan_largest_jpeg(data)


RAW_EXTENSIONS = {".cr2", ".cr3", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".dng", ".rw2", ".orf", ".raf"}


def is_raw(filename: str) -> bool:
    return os.path.splitext(filename or "")[1].lower() in RAW_EXTENSIONS
