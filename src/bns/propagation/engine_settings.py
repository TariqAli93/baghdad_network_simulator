"""Engine settings that change results, readable without starting the engine.

They are part of every propagation cache key (bns.simulation.jobs), so a cached
path-gain map is never reused across engine versions or settings.
"""

from __future__ import annotations

from importlib.metadata import version

CPU_VARIANT = "llvm_ad_mono_polarized"
GPU_VARIANT = "cuda_ad_mono_polarized"
# Execution backends. CPU is the production path (the target laptop has no NVIDIA GPU);
# GPU is optional. The variant is part of the engine fingerprint, hence of every cache
# key: CPU and GPU maps are cached separately and never mixed.
VARIANTS = {"cpu": CPU_VARIANT, "gpu": GPU_VARIANT}

# Sionna RT keeps diffracting wedges in a hash table and drops a wedge whose slot is
# taken. Its default of 10,000 slots loses more than 1 dB of diffracted power in a city
# scene (docs/benchmarks.md, E4). The larger table changes no physics.
SIONNA_DEFAULT_WEDGE_SLOTS = 10_000
WEDGE_TABLE_SLOTS = 2**20

# Sionna RT 2.2.0 spawns a diffracted ray from the diffraction point offset by eps*(1+max|p|) towards a target only
# 1 m away, which tilts it by up to ~1e-2 rad far from the scene origin, while its field and radio-map weight are
# computed for the sampled Keller-cone direction. A nearly horizontal diffracted ray then lands in a cell with a
# weight of ~1e15 (path gain above 1). bns.propagation.sionna_engine traces it in the sampled direction; maps traced
# before this correction have another cache key.
DIFFRACTED_RAY_DIRECTION = "sampled"


def engine_fingerprint(backend: str = "cpu") -> dict:
    if backend not in VARIANTS:
        raise ValueError(f"backend must be one of {sorted(VARIANTS)}, not {backend!r}.")
    return {"sionna-rt": version("sionna-rt"), "mitsuba": version("mitsuba"),
            "drjit": version("drjit"), "variant": VARIANTS[backend],
            "wedge_table_slots": WEDGE_TABLE_SLOTS, "diffracted_ray_direction": DIFFRACTED_RAY_DIRECTION}


def before_diffracted_ray_correction(engine: dict) -> dict:
    """The fingerprint the same engine had before the diffracted-ray correction: the job keys of runs recorded
    before it (bns.app.reopen). Their maps are never reused."""
    return {k: v for k, v in engine.items() if k != "diffracted_ray_direction"}


def backend_of(engine: dict) -> str:
    """'cpu' or 'gpu' from an engine fingerprint."""
    for name, variant in VARIANTS.items():
        if engine.get("variant") == variant:
            return name
    raise ValueError(f"Unknown engine variant {engine.get('variant')!r}.")
