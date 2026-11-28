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
