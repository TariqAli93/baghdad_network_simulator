"""GeoTIFF writer of result grids: float32 values unchanged, the grid's own local transverse Mercator, read back
independently (Pillow for the pixels and tags, pyproj for the projection)."""

import numpy as np
import pytest
from PIL import Image
from pyproj import CRS

from bns.reporting import geotiff as gt

PROJ = "+proj=tmerc +lat_0=33.328 +lon_0=44.4085 +k=1 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs"


def grid(ny=5, nx=7):
    """Rows south to north (the run convention); every row distinct, with NaN and -inf cells."""
    v = (np.arange(ny * nx, dtype=np.float32).reshape(ny, nx) * np.float32(0.37)) - np.float32(80.1)
    v[0, 0] = np.nan
    v[1, 2] = -np.inf
    v[-1, -1] = np.float32(1e-38)               # subnormal-adjacent value: bits must survive
    return v


def test_proj_string_parses_to_the_area_projection_and_back():
    crs = gt.TransverseMercator.from_proj(PROJ)
    assert (crs.lat0, crs.lon0, crs.k, crs.false_easting, crs.false_northing) == (33.328, 44.4085, 1.0, 0.0, 0.0)
    assert CRS(crs.proj_string()).equals(CRS(PROJ))


@pytest.mark.parametrize("text", ["+proj=utm +zone=38 +datum=WGS84 +units=m",
                                  "+proj=tmerc +lat_0=33 +lon_0=44 +k=1 +x_0=0 +y_0=0 +datum=WGS84 +units=ft",
                                  "+proj=tmerc +lat_0=33 +lon_0=44 +ellps=intl +units=m", "EPSG:4326"])
def test_other_projections_are_refused_never_approximated(text):
    with pytest.raises(ValueError):
        gt.TransverseMercator.from_proj(text)


def test_round_trip_keeps_every_float32_bit_and_the_geometry(tmp_path):
    v = grid()
    path = tmp_path / "g.tif"
    gt.write_geotiff(path, v, x0=-487.5, y0=-462.5, cell_size_m=25.0, crs=gt.TransverseMercator.from_proj(PROJ),
                     description="Custom Experiment · test")
    back = gt.read_geotiff(path)
    assert back.values.dtype == np.float32 and back.values.shape == v.shape
    assert back.values.tobytes() == v.tobytes()                       # bit-identical, rows south to north again
    assert (back.x0, back.y0, back.cell_size_m) == (-487.5, -462.5, 25.0)
    assert back.crs == gt.TransverseMercator.from_proj(PROJ)
    assert back.description == "Custom Experiment · test"
    assert back.nodata == "nan"


def test_pillow_reads_the_file_independently(tmp_path):
    v = grid()
    path = tmp_path / "g.tif"
    gt.write_geotiff(path, v, x0=10.0, y0=20.0, cell_size_m=10.0, crs=gt.TransverseMercator.from_proj(PROJ))
    with Image.open(path) as im:
        assert im.mode == "F" and im.size == (7, 5)
        pixels = np.asarray(im, dtype=np.float32)
        tags = dict(im.tag_v2)
    assert pixels[::-1].tobytes() == v.tobytes()                       # the file is north-up (GeoTIFF convention)
    assert tuple(tags[gt.MODEL_PIXEL_SCALE]) == (10.0, 10.0, 0.0)
    # PixelIsPoint: the tie point is the centre of the south-west cell, raster point (0, ny - 1)
    assert tuple(tags[gt.MODEL_TIEPOINT]) == (0.0, 4.0, 0.0, 10.0, 20.0, 0.0)
    keys = gt.decode_geokeys(tags[gt.GEO_KEY_DIRECTORY], tags.get(gt.GEO_DOUBLE_PARAMS, ()),
                             tags.get(gt.GEO_ASCII_PARAMS, ""))
    assert keys[gt.GT_MODEL_TYPE] == 1 and keys[gt.GT_RASTER_TYPE] == gt.RASTER_PIXEL_IS_POINT
    assert keys[gt.PROJECTED_CS_TYPE] == keys[gt.PROJECTION] == gt.USER_DEFINED
    assert keys[gt.PROJ_COORD_TRANS] == gt.CT_TRANSVERSE_MERCATOR and keys[gt.PROJ_LINEAR_UNITS] == 9001
    assert keys[gt.GEOGRAPHIC_TYPE] == 4326
    assert (keys[gt.PROJ_NAT_ORIGIN_LAT], keys[gt.PROJ_NAT_ORIGIN_LONG]) == (33.328, 44.4085)
    assert (keys[gt.PROJ_SCALE_AT_NAT_ORIGIN], keys[gt.PROJ_FALSE_EASTING], keys[gt.PROJ_FALSE_NORTHING]) == (1, 0, 0)
    assert CRS(gt.crs_from_geokeys(keys).proj_string()).equals(CRS(PROJ))


def test_cell_centres_follow_from_the_tie_point(tmp_path):
    v = grid(3, 4)
    path = tmp_path / "g.tif"
    gt.write_geotiff(path, v, x0=-15.0, y0=-5.0, cell_size_m=10.0, crs=gt.TransverseMercator.from_proj(PROJ))
    back = gt.read_geotiff(path)
    np.testing.assert_array_equal(back.x_centers, [-15.0, -5.0, 5.0, 15.0])
    np.testing.assert_array_equal(back.y_centers, [-5.0, 5.0, 15.0])


def test_only_two_dimensional_float32_grids_are_written(tmp_path):
    crs = gt.TransverseMercator.from_proj(PROJ)
    with pytest.raises(ValueError):
        gt.write_geotiff(tmp_path / "a.tif", np.zeros((2, 2), dtype=np.float64), x0=0, y0=0, cell_size_m=1, crs=crs)
    with pytest.raises(ValueError):
        gt.write_geotiff(tmp_path / "b.tif", np.zeros((2, 2, 2), dtype=np.float32), x0=0, y0=0, cell_size_m=1,
                         crs=crs)
    with pytest.raises(ValueError):
        gt.write_geotiff(tmp_path / "c.tif", np.zeros((2, 2), dtype=np.float32), x0=0, y0=0, cell_size_m=0, crs=crs)
