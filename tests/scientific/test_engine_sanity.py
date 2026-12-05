"""The ray tracer against closed-form physics. Opt-in: `uv run pytest -m engine`.

Each test runs one validation experiment through the real engine (in an
isolated worker, like every simulation) and checks the physics it reports.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.engine


OUT = Path(tempfile.mkdtemp(prefix="bns-engine-tests-"))     # never the committed Phase 0 records


def run_experiment(name: str) -> dict:
    subprocess.run([sys.executable, str(ROOT / "scripts" / "poc_validate.py"), name], cwd=ROOT,
                   env={**os.environ, "BNS_PHASE0_OUT": str(OUT)}, check=False)
    return json.loads((OUT / name / "result.json").read_text())


def test_free_space_matches_friis_at_every_band():
    result = run_experiment("e1")
    assert result["orientation_ok"], "grid axes are swapped"
    for band in result["bands"]:
        assert abs(band["mean_db"]) < 0.01
        assert band["max_abs_db"] <= result["tolerances"]["analytic_max_abs_db"]
    errors = [row["max_abs_db"] for row in result["convergence_3p5ghz"]]
    assert errors == sorted(errors, reverse=True), "error must fall as rays are added"


def test_ground_reflection_matches_fresnel_and_shows_brewster_dip():
    result = run_experiment("e2")
    assert result["checks"] == {"matches_slab_formula": True,
                                "brewster_dip_for_vertical": True,
                                "no_dip_for_horizontal": True}
    for row in result["rows"]:
        assert row["reflectance_max_abs_error"] < 0.005


def test_diffraction_follows_knife_edge_theory_near_the_shadow_boundary():
    result = run_experiment("e3")
    for row in result["rows"]:
        assert abs(row["near_boundary_difference_db"]) <= result["tolerances"]["diffraction_db"]
        assert abs(row["scaling_measured_db"] - row["scaling_expected_db"]) <= 2.0
        assert row["shadow_cells_without_energy"] == 0
    losses = [row["deep_shadow_measured_db"] for row in result["rows"]]
    assert losses == sorted(losses), "higher bands must lose more in the shadow"


def test_diffracted_rays_keep_their_sampled_direction_far_from_the_origin():
    """A roof edge 1.7 km from the scene origin, lit almost along its length from an antenna 3 m above it (a rooftop
    site): its diffracted rays leave nearly parallel to the receiver plane. Sionna RT 2.2.0 spawned them from a point
    offset by eps*(1+max|p|) (about 1 cm here) towards a target 1 m away, so they hit the plane in cells their weight
    was not computed for (path gain above 1, run failure on 2026-12-05). Diffraction alone never exceeds free space by
    more than 6 dB away from the building."""
    import numpy as np
    from shapely.geometry import box

    from bns.geospatial.grid import Grid
    from bns.geospatial.osm_scene import Building, SceneSettings, write_scene
    from bns.propagation.engine_settings import engine_fingerprint
    from bns.simulation import propagation as prop
    from bns.simulation.cache import PathGainCache, scene_fingerprint
    from bns.simulation.jobs import Antenna, Mechanisms, PropagationJob

    out = OUT / "grazing-diffraction"
    footprint = box(1690.0, 1300.0, 1710.0, 1490.0)
    write_scene(out / "scene", [Building(footprint, 15.0, "test", (1,))], SceneSettings(), (2100.0, 1750.0))
    tx = (1709.0, 1480.0, 18.0)
    grid = Grid((0.0, 0.0), (4200.0, 3500.0), 10.0, 1.5)
    job = PropagationJob(scene_fingerprint(out / "scene"), str(out / "scene"), 1.8e9, tx,
                         Antenna("iso", "V", (0.0, 0.0, 0.0)), grid,
                         Mechanisms(2, False, False, True, False, False, False), 10**9, (1,), engine_fingerprint("cpu"))
    cache = PathGainCache(out / "cache")
    prop.compute([job], cache, work_dir=out / "work")
    gain = np.asarray(cache.get(job.key())[0], dtype=float)

    ny, nx = grid.shape
    x = -2100.0 + (np.arange(nx) + 0.5) * 10.0
    y = -1750.0 + (np.arange(ny) + 0.5) * 10.0
    d = np.sqrt((x[None] - tx[0]) ** 2 + (y[:, None] - tx[1]) ** 2 + (tx[2] - 1.5) ** 2)
    free_space = (299792458.0 / 1.8e9 / (4 * np.pi * d)) ** 2
    near = (np.abs(x[None] - 1700.0) < 60.0) & (np.abs(y[:, None] - 1395.0) < 145.0)
    assert gain.max() <= 1.0
    assert np.all(gain[~near] <= 4 * free_space[~near]), \
        f"diffraction exceeds free space by {10 * np.log10((gain[~near] / free_space[~near]).max()):.1f} dB"
