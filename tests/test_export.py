import os
import zipfile

from app import export


def _sections(tmp_path):
    from .conftest import make_image_bytes
    photos = []
    for i, kind in enumerate(["outdoor", "indoor", "outdoor"]):
        p = tmp_path / f"shot_{i}.jpg"
        p.write_bytes(make_image_bytes(kind, seed=20 + i, exif_ts="2026:02:14 10:00:0%d" % i))
        photos.append(str(p))
    return [{"name": "Mehendi", "photos": photos}]


def test_build_pdf_header_and_pages(tmp_path):
    cover = {"couple_names": "Pytest & Example", "wedding_date": "14 February 2026",
             "venue": "Test Palace", "photographer": "Test Studio", "cover_photo": None}
    pdf = export.build_pdf(cover, _sections(tmp_path), "© Test Studio")
    assert pdf[:5] == b"%PDF-"
    assert len(pdf) > 50_000


def test_three_sections_give_five_pages(tmp_path):
    """1 cover + 3 ceremony pages + 1 back cover = 5 (was 7 before the fix)."""
    from .conftest import make_image_bytes
    sections = []
    for name in ("Mehendi", "Sangeet", "Baraat"):
        p = tmp_path / f"{name}.jpg"
        p.write_bytes(make_image_bytes("outdoor", seed=hash(name) & 0xFF))
        sections.append({"name": name, "photos": [str(p)]})
    cover = {"couple_names": "Pytest & Example", "wedding_date": "", "venue": "",
             "photographer": "", "cover_photo": None}
    pages = export.build_pages(cover, sections, "")
    assert len(pages) == 5


def test_build_zip_with_prefix(tmp_path):
    zf_sections = [{"name": "Pheras", "photos": []}]
    from .conftest import make_image_bytes
    for i in range(3):
        p = tmp_path / f"orig_name_{i}.jpg"
        p.write_bytes(make_image_bytes("outdoor", seed=30 + i))
        zf_sections[0]["photos"].append((f"orig_name_{i}.jpg", str(p)))
    dest = str(tmp_path / "out.zip")
    info = export.build_zip(zf_sections, dest, prefix="RohitIshani")
    with zipfile.ZipFile(dest) as zf:
        names = zf.namelist()
    assert info["written"] == 3 and info["missing"] == []
    assert all(n.startswith("Pheras/RohitIshani_000") for n in names)
    assert any(n.endswith("RohitIshani_0001.jpg") for n in names)


def test_build_zip_keeps_original_names_without_prefix(tmp_path):
    from .conftest import make_image_bytes
    p = tmp_path / "camera_filename.jpg"
    p.write_bytes(make_image_bytes("indoor", seed=40))
    dest = str(tmp_path / "out.zip")
    info = export.build_zip([{"name": "Walima", "photos": [("camera_filename.jpg", str(p))]}], dest)
    with zipfile.ZipFile(dest) as zf:
        assert "Walima/camera_filename.jpg" in zf.namelist()


def test_build_zip_missing_file_reported(tmp_path):
    dest = str(tmp_path / "out.zip")
    info = export.build_zip([{"name": "Sangeet", "photos": [("gone.jpg", str(tmp_path / "gone.jpg"))]}], dest)
    assert info["written"] == 0
    assert info["missing"] == ["Sangeet/gone.jpg"]
    with zipfile.ZipFile(dest) as zf:
        assert "MISSING.txt" in zf.namelist()


def test_build_zip_bad_ceremony_name_sanitized(tmp_path):
    from .conftest import make_image_bytes
    p = tmp_path / "x.jpg"
    p.write_bytes(make_image_bytes("outdoor", seed=41))
    dest = str(tmp_path / "out.zip")
    export.build_zip([{"name": "Pheras: the / sacred?", "photos": [("x.jpg", str(p))]}], dest)
    with zipfile.ZipFile(dest) as zf:
        names = zf.namelist()
    assert names and not any((":" in n or "?" in n) for n in names)


def test_share_html_proofing_markers(tmp_path):
    sections = [{"name": "Baraat", "photos": []}]
    from .conftest import make_image_bytes
    for i in range(2):
        p = tmp_path / f"pick_{i}.jpg"
        p.write_bytes(make_image_bytes("outdoor", seed=50 + i))
        sections[0]["photos"].append({"path": str(p), "name": f"pick_{i}.jpg", "id": 900 + i})
    html = export.build_share_html(
        {"couple_names": "Pytest & Example", "wedding_date": "2026-02-14",
         "venue": "Test Palace", "photographer": "Test Studio"},
        sections, "© Test Studio",
    )
    for marker in ("proofBar", "data-name=", "data-id=", "Download my picks",
                   "pick_0.jpg", "© Test Studio", "Pytest &amp; Example", ".view"):
        assert marker in html, marker
