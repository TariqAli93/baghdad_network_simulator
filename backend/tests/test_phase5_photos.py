"""Observation photographs (A12) and the observation method (schema 0006): images only (checked by their bytes),
size-limited, their metadata (EXIF, GPS, text chunks) stripped losslessly, stored as artifacts and linked by
building_observations.photo_artifact_id; the method is written to the exported observations file."""

from __future__ import annotations

import io
import struct
import zlib

import pytest
from archive_tree import AREA, project_root
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from studio_data import TOKEN

from bns_studio.database import models as m
from bns_studio.main import create_app
from bns_studio.services import areas as sa
from bns_studio.settings import Settings

H = {"X-CSRF-Token": TOKEN}
BUILDING = "way/919688856"


def jpeg_with_exif() -> bytes:
    """A real JPEG with an APP1 Exif segment holding an invented GPS position (fixture values)."""
    im = Image.new("RGB", (8, 8), (200, 30, 30))
    exif = Image.Exif()
    exif[0x8825] = {1: "N", 2: (33.0, 19.0, 41.0), 3: "E", 4: (44.0, 24.0, 30.0)}     # GPSInfo (fixture)
    exif[0x010F] = "FixtureCam"                                                     # Make
    out = io.BytesIO()
    im.save(out, "JPEG", exif=exif.tobytes())
    return out.getvalue()


def png_with_text() -> bytes:
    im = Image.new("RGB", (4, 4), (0, 120, 0))
    out = io.BytesIO()
    im.save(out, "PNG")
    raw = out.getvalue()
    chunk = b"Comment\x00observer at home (fixture)"
    text = struct.pack(">I", len(chunk)) + b"tEXt" + chunk + struct.pack(">I", zlib.crc32(b"tEXt" + chunk))
    return raw[:33] + text + raw[33:]                                   # after IHDR


def test_image_types_are_recognised_by_their_bytes_and_metadata_is_stripped():
    j = jpeg_with_exif()
    assert sa.photo_type(j) == ("image/jpeg", ".jpg") and b"Exif" in j
    clean = sa.strip_metadata(j, "image/jpeg")
    assert b"Exif" not in clean and b"FixtureCam" not in clean
    with Image.open(io.BytesIO(clean)) as im:
        assert im.size == (8, 8) and not im.getexif()
    with Image.open(io.BytesIO(j)) as a, Image.open(io.BytesIO(clean)) as b:
        assert a.tobytes() == b.tobytes()                              # pixels untouched (lossless)
    p = png_with_text()
    assert sa.photo_type(p) == ("image/png", ".png")
    clean = sa.strip_metadata(p, "image/png")
    assert b"tEXt" not in clean and b"fixture" not in clean
    with Image.open(io.BytesIO(clean)) as im:
        im.load()
    for bad in (b"GIF89a....", b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"%PDF-1.7", b"MZ\x90\x00", b""):
        with pytest.raises(sa.ApiError):
            sa.photo_type(bad)


def plain_jpeg(progressive: bool = False, colour=(10, 90, 200)) -> bytes:
    im = Image.new("RGB", (16, 16), colour)
    out = io.BytesIO()
    im.save(out, "JPEG", progressive=progressive, quality=90)
    return out.getvalue()


def app1(payload: bytes) -> bytes:
    return b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload


def png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def no_gps(clean: bytes) -> None:
    """Nothing of the Exif segment (its GPS IFD and the fixture strings) is left, and Pillow sees no Exif."""
    assert b"Exif\x00\x00" not in clean and b"FixtureCam" not in clean and b"FixtureGPS" not in clean
    with Image.open(io.BytesIO(clean)) as im:
        assert not im.getexif() and not im.getexif().get_ifd(0x8825)


def jpeg_segments(raw: bytes) -> list[int]:
    """The marker of every segment before the first scan (and the scan's own)."""
    out, i = [], 2
    while i < len(raw) and raw[i] == 0xFF:
        marker = raw[i + 1]
        out.append(marker)
        if marker == 0xDA:
            break
        i += 2 + int.from_bytes(raw[i + 2:i + 4], "big")
    return out


def gps_exif() -> bytes:
    exif = Image.Exif()
    exif[0x8825] = {1: "N", 2: (33.0, 19.0, 41.0), 3: "E", 4: (44.0, 24.0, 30.0), 27: b"ASCII\x00\x00\x00FixtureGPS"}
    exif[0x010F] = "FixtureCam"
    return exif.tobytes()                                               # b"Exif\0\0" + TIFF (Pillow 13)


def test_a_second_frame_after_the_primary_image_is_dropped_with_its_gps():
    """An MPO (a second JPEG after the first one's EOI) keeps nothing of the second frame."""
    first = plain_jpeg()
    second = jpeg_with_exif()
    clean = sa.strip_metadata(first + second, "image/jpeg")
    assert clean.endswith(b"\xff\xd9") and clean.count(b"\xff\xd8") == 1
    no_gps(clean)
    with Image.open(io.BytesIO(first)) as a, Image.open(io.BytesIO(clean)) as b:
        assert a.tobytes() == b.tobytes()


def test_data_after_the_end_of_image_is_dropped():
    raw = plain_jpeg() + b"<html><script>alert('fixture')</script></html>"
    clean = sa.strip_metadata(raw, "image/jpeg")
    assert b"<html" not in clean and b"script" not in clean and clean.endswith(b"\xff\xd9")


def test_app_segments_are_dropped_everywhere_also_between_and_after_scans():
    """APP1 (Exif with GPS) after the first scan of a progressive JPEG and before its EOI is dropped, as is every
    APPn and comment before the first scan (only the frame, tables and scans are kept)."""
    raw = plain_jpeg(progressive=True)
    assert raw.count(b"\xff\xda") > 1                                   # several scans
    second_scan = raw.index(b"\xff\xda", raw.index(b"\xff\xda") + 2)
    before_tables = raw.rfind(b"\xff\xc4", 0, second_scan)              # the tables before the second scan
    at = before_tables if before_tables > raw.index(b"\xff\xda") else second_scan
    crafted = raw[:at] + app1(gps_exif()) + raw[at:-2] + app1(gps_exif()) + b"\xff\xfe\x00\x0cFixtureCam" + \
        raw[-2:]
    with Image.open(io.BytesIO(crafted)) as im:
        im.load()                                                       # still a valid image
    clean = sa.strip_metadata(crafted, "image/jpeg")
    no_gps(clean)
    assert all(not 0xE0 <= m <= 0xEF and m != 0xFE for m in jpeg_segments(clean))
    with Image.open(io.BytesIO(raw)) as a, Image.open(io.BytesIO(clean)) as b:
        assert a.tobytes() == b.tobytes()
    with_exif = sa.strip_metadata(jpeg_with_exif(), "image/jpeg")
    assert jpeg_segments(with_exif)[0] not in range(0xE0, 0xF0)        # no JFIF / Exif APPn either
    no_gps(with_exif)


def test_png_keeps_only_the_whitelisted_chunks():
    """Private (zxIf) and C2PA (caBX) chunks, text and trailing bytes after IEND are dropped; the chunks a decoder
    needs (IHDR, PLTE, IDAT, IEND) and the colour/transparency/physical chunks are kept."""
    im = Image.new("RGB", (4, 4), (0, 120, 0))
    out = io.BytesIO()
    im.save(out, "PNG", dpi=(72, 72))
    raw = out.getvalue()
    head = raw[:33]
    crafted = (head + png_chunk(b"zxIf", b"FixtureGPS 33.3280N 44.4083E") + png_chunk(b"caBX", b"c2pa FixtureCam")
               + png_chunk(b"gAMA", struct.pack(">I", 45455)) + raw[33:] + b"FixtureGPS trailing")
    with Image.open(io.BytesIO(crafted)) as check:
        check.load()
    clean = sa.strip_metadata(crafted, "image/png")
    assert b"zxIf" not in clean and b"caBX" not in clean and b"Fixture" not in clean
    assert clean.endswith(png_chunk(b"IEND", b""))
    kinds = []
    i = 8
    while i < len(clean):
        n = int.from_bytes(clean[i:i + 4], "big")
        kinds.append(clean[i + 4:i + 8])
        i += 12 + n
    assert set(kinds) <= set(sa.PNG_KEEP) and {b"IHDR", b"IDAT", b"IEND", b"gAMA", b"pHYs"} <= set(kinds)
    with Image.open(io.BytesIO(raw)) as a, Image.open(io.BytesIO(clean)) as b:
        assert a.tobytes() == b.tobytes()


def test_unreadable_structures_are_refused():
    for bad in (b"\xff\xd8\xff\xe0\x00\x10JFIF",                      # truncated segment, no scan
                b"\xff\xd8\xff\xd9",                                   # no scan before the end
                plain_jpeg()[:-200]):                                  # no end of image
        with pytest.raises(sa.ApiError):
            sa.strip_metadata(bad, "image/jpeg")
    with pytest.raises(sa.ApiError):
        sa.strip_metadata(b"\x89PNG\r\n\x1a\n" + png_chunk(b"IDAT", b"x"), "image/png")       # IHDR must be first


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("BNS_EXPERIMENTS_DIR", raising=False)
    monkeypatch.setenv("BNS_STUDIO_AUTO_IMPORT", "0")
    root, db, _store = project_root(tmp_path / "a")
    db.dispose()
    settings = Settings(root=root, data_dir=tmp_path / "a" / "studio", static_dir=tmp_path / "dist",
                        session_token=TOKEN)
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as c:
        yield c, root


def _observation(c):
    r = c.post(f"/api/v1/study-areas/{AREA}/observations", headers=H,
               json={"building_id": BUILDING, "variant": "synthetic_urban-seed42+fp_3d_globfp",
                     "method_class": "measured", "height_m": 56.5, "method": "laser rangefinder, three readings",
                     "source": "field visit"})
    assert r.status_code == 201, r.text
    return r.json()


def test_a_photo_is_attached_shown_and_detached_through_the_api(client):
    c, root = client
    o = _observation(c)
    assert o["method"] == "laser rangefinder, three readings" and o["photo_artifact_id"] is None
    r = c.post(f"/api/v1/study-areas/{AREA}/observations/{o['id']}/photo", headers=H,
               data={"revision": str(o["revision"])}, files={"file": ("roof.JPG", jpeg_with_exif(), "image/jpeg")})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["photo_artifact_id"].startswith("photo-") and out["revision"] == o["revision"] + 1
    body = c.get(f"/api/v1/artifacts/{out['photo_artifact_id']}")
    assert body.status_code == 200 and body.headers["content-type"] == "image/jpeg" and b"Exif" not in body.content
    stale = c.post(f"/api/v1/study-areas/{AREA}/observations/{o['id']}/photo", headers=H,
                   data={"revision": str(o["revision"])}, files={"file": ("x.jpg", jpeg_with_exif(), "image/jpeg")})
    assert stale.status_code == 409
    for name, raw in (("evil.jpg", b"<svg/>"), ("big.jpg", b"\xff\xd8\xff" + b"0" * (sa.MAX_PHOTO_BYTES + 1))):
        bad = c.post(f"/api/v1/study-areas/{AREA}/observations/{o['id']}/photo", headers=H,
                     data={"revision": str(out["revision"])}, files={"file": (name, raw, "image/jpeg")})
        assert bad.status_code in (413, 422), (name, bad.text)
    gone = c.delete(f"/api/v1/study-areas/{AREA}/observations/{o['id']}/photo", headers=H,
                    params={"revision": out["revision"]})
    assert gone.status_code == 200 and gone.json()["photo_artifact_id"] is None
    assert c.get(f"/api/v1/artifacts/{out['photo_artifact_id']}").status_code == 200       # never deleted


def test_the_method_is_written_to_the_exported_observations_file(client):
    c, _root = client
    o = _observation(c)
    rows = sa.export_rows([o])
    assert rows[0]["method"] == "laser rangefinder, three readings"
    from bns.geospatial import heights as ht

    text = ht.render_observations_csv(rows, comment="test").decode("utf-8")
    assert "laser rangefinder, three readings" in text
    upd = c.put(f"/api/v1/study-areas/{AREA}/observations/{o['id']}", headers=H,
                json={"revision": o["revision"], "method_class": "measured", "height_m": 56.5,
                      "method": "total station"})
    assert upd.status_code == 200 and upd.json()["method"] == "total station"
    with c.app.state.db.session() as s:
        assert s.scalar(select(m.BuildingObservation.method)) == "total station"
