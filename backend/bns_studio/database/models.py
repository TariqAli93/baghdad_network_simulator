"""The studio database (SQLite): application metadata, relationships, jobs and provenance.

Derived from the scientific core's own records, not from a theoretical model:
- experiments, carriers and stations mirror bns.app.experiments.Experiment, bns.app.carriers (carrier dicts) and
  bns.app.workspace.Station / StationCarrier; `carriers_mode` keeps the core's distinction: "all" is
  Station.carriers is None (every selected carrier, the station's own values), "explicit" is a tuple of
  StationCarrier (an explicit empty list means the station transmits on no carrier);
- runs are immutable snapshots of a run folder's recorded files (manifest copied verbatim, checksums); the
  classification is the run's own (bns.analysis.classification.from_manifest), never re-derived here;
- path-gain cache entries are indexed by the core's content key (bns.simulation.jobs.PropagationJob.key), never a
  second key.

Large arrays stay in files (run folders, the path-gain cache, artifacts); rows hold paths and SHA-256 checksums.
Identifiers are UUIDv7 text; buildings also have an integer row id for the R*Tree index. Timestamps are ISO 8601
UTC text, as the legacy records use.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from bns_studio.database.ids import uuid7


def utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSON, list[Any]: JSON}


def _id() -> Mapped[str]:
    return mapped_column(String(36), primary_key=True, default=uuid7)


def _created() -> Mapped[str]:
    return mapped_column(String(40), default=utcnow, nullable=False)


# ------------------------------------------------------------------ projects and study areas

class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = _id()
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    legacy_area: Mapped[str | None] = mapped_column(String(64), unique=True)   # the study area it was imported from
    state: Mapped[dict[str, Any] | None] = mapped_column(JSON)                  # what was open (screen, area, ...)
    last_opened_at: Mapped[str | None] = mapped_column(String(40))
    archived_at: Mapped[str | None] = mapped_column(String(40))                # archived (read-only)
    deleted_at: Mapped[str | None] = mapped_column(String(40))                 # in the trash (restorable)
    duplicated_from: Mapped[str | None] = mapped_column(String(36))            # the project it was copied from
    created_at: Mapped[str] = _created()
    updated_at: Mapped[str] = mapped_column(String(40), default=utcnow, onupdate=utcnow)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": revision}

    study_areas: Mapped[list[StudyArea]] = relationship(back_populates="project", cascade="all, delete-orphan")


class StudyArea(Base):
    __tablename__ = "study_areas"
    id: Mapped[str] = _id()
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(64))                         # immutable scientific key
    display_name: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    archived_at: Mapped[str | None] = mapped_column(String(40))
    deleted_at: Mapped[str | None] = mapped_column(String(40))
    revised_from: Mapped[str | None] = mapped_column(String(36))
    duplicated_from: Mapped[str | None] = mapped_column(String(36))
    role: Mapped[str] = mapped_column(String(64), default="")
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    geometry_geojson: Mapped[dict[str, Any]] = mapped_column(JSON)       # receiver area, WGS84 polygon
    clip_geojson: Mapped[dict[str, Any] | None] = mapped_column(JSON)    # receiver area + margin
    shape_kind: Mapped[str] = mapped_column(String(16), default="rectangle")
    shape_params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # centre, size or radius, as entered
    local_crs: Mapped[str] = mapped_column(Text)                         # proj string of the scene frame
    center_lat: Mapped[float] = mapped_column(Float)
    center_lon: Mapped[float] = mapped_column(Float)
    area_m2: Mapped[float] = mapped_column(Float)
    margin_m: Mapped[float] = mapped_column(Float, default=0.0)
    snapshot: Mapped[str | None] = mapped_column(String(128))
    primary_variant: Mapped[str | None] = mapped_column(String(128))
    source: Mapped[str] = mapped_column(String(16), default="config")    # config | drawn
    config_sha256: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[str] = _created()
    revision: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": revision}
    __table_args__ = (UniqueConstraint("project_id", "name"),
                      CheckConstraint("shape_kind IN ('polygon', 'rectangle', 'circle')", name="shape_kind"))

    project: Mapped[Project] = relationship(back_populates="study_areas")


class OsmSnapshot(Base):
    __tablename__ = "osm_snapshots"
    id: Mapped[str] = _id()
    study_area_id: Mapped[str | None] = mapped_column(ForeignKey("study_areas.id", ondelete="SET NULL"), index=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    source: Mapped[str] = mapped_column(String(16))                     # overpass | file
    endpoint: Mapped[str | None] = mapped_column(Text)
    query: Mapped[str | None] = mapped_column(Text)
    fetched_at: Mapped[str | None] = mapped_column(String(40))
    bbox: Mapped[list[Any] | None] = mapped_column(JSON)
    sha256: Mapped[str] = mapped_column(String(64))
    path: Mapped[str] = mapped_column(Text)                             # relative to the project root
    license_note: Mapped[str] = mapped_column(Text, default="")


class SceneBuild(Base):
    __tablename__ = "scene_builds"
    id: Mapped[str] = _id()
    study_area_id: Mapped[str] = mapped_column(ForeignKey("study_areas.id", ondelete="CASCADE"), index=True)
    osm_snapshot_id: Mapped[str | None] = mapped_column(ForeignKey("osm_snapshots.id", ondelete="SET NULL"))
    variant: Mapped[str] = mapped_column(String(128))
    scene_path: Mapped[str] = mapped_column(Text)
    scene_fingerprint: Mapped[str | None] = mapped_column(String(64))
    quality_report: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    building_count: Mapped[int] = mapped_column(Integer, default=0)
    buildings_sha256: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[str] = _created()
    __table_args__ = (UniqueConstraint("study_area_id", "variant"),)


class Building(Base):
    """One footprint of a built scene with its current height record (history in building_height_history)."""
    __tablename__ = "buildings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)   # R*Tree id
    uuid: Mapped[str] = mapped_column(String(36), unique=True, default=uuid7)
    scene_build_id: Mapped[str] = mapped_column(ForeignKey("scene_builds.id", ondelete="CASCADE"), index=True)
    building_key: Mapped[str] = mapped_column(String(128))              # bns building_id (way/123, 3d_globfp/…)
    # a building id can stand for several footprints (pieces of one OSM multipolygon share the id): 0, 1, …
    piece: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    structure_tags: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=dict)   # recorded OSM tags
    footprint_geojson: Mapped[dict[str, Any]] = mapped_column(JSON)
    footprint_area_m2: Mapped[float | None] = mapped_column(Float)
    height_m: Mapped[float | None] = mapped_column(Float)
    height_category: Mapped[str] = mapped_column(String(16))           # observed | estimated | placeholder
    height_source: Mapped[str | None] = mapped_column(Text)
    display_category: Mapped[str] = mapped_column(String(16))          # adds "synthetic" (model:*)
    excluded_kind: Mapped[str | None] = mapped_column(String(32))      # monument, memorial, artwork
    __table_args__ = (UniqueConstraint("scene_build_id", "building_key", "piece"),)


class BuildingHeightHistory(Base):
    __tablename__ = "building_height_history"
    id: Mapped[str] = _id()
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id", ondelete="CASCADE"), index=True)
    height_m: Mapped[float | None] = mapped_column(Float)
    category: Mapped[str] = mapped_column(String(16))
    source: Mapped[str | None] = mapped_column(Text)
    method: Mapped[str | None] = mapped_column(Text)
    reference: Mapped[str | None] = mapped_column(Text)
    uncertainty_m: Mapped[float | None] = mapped_column(Float)
    alternatives: Mapped[list[Any]] = mapped_column(JSON, default=list)
    warnings: Mapped[list[Any]] = mapped_column(JSON, default=list)
    # the untouched original values (CLAUDE.md: every height keeps them): OSM tags as downloaded, conflict flag
    original_height_tag: Mapped[str | None] = mapped_column(Text)
    original_levels_tag: Mapped[str | None] = mapped_column(Text)
    height_conflict: Mapped[bool | None] = mapped_column(Boolean)
    origin: Mapped[str] = mapped_column(String(16))                    # import | user | observation
    note: Mapped[str] = mapped_column(Text, default="")
    recorded_at: Mapped[str] = _created()


class BuildingObservation(Base):
    """A field or desk observation of a building's height (A12), kept apart from the scene's recorded heights: it
    enters a dataset only through a rebuild with the core's observation rules (method classes of
    configs/study_area.yaml), which makes a new scene variant; nothing here changes an existing scene."""
    __tablename__ = "building_observations"
    id: Mapped[str] = _id()
    study_area_id: Mapped[str] = mapped_column(ForeignKey("study_areas.id", ondelete="CASCADE"), index=True)
    building_key: Mapped[str] = mapped_column(String(128), index=True)
    height_m: Mapped[float | None] = mapped_column(Float)
    levels: Mapped[int | None] = mapped_column(Integer)
    # measured | documented | storey_count | visual_estimate (the core's method classes)
    method_class: Mapped[str] = mapped_column(String(24))
    method: Mapped[str] = mapped_column(Text, default="", server_default="")   # how, in words (laser, drawing ...)
    uncertainty_m: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(Text, default="")
    note: Mapped[str] = mapped_column(Text, default="")
    observed_at: Mapped[str | None] = mapped_column(String(40))
    observer: Mapped[str] = mapped_column(String(80), default="")
    photo_artifact_id: Mapped[str | None] = mapped_column(ForeignKey("artifacts.id", ondelete="SET NULL"))
    priority: Mapped[str | None] = mapped_column(String(8))         # worklist priority (P0, P1, P2, S) when listed
    status: Mapped[str] = mapped_column(String(16), default="recorded")   # recorded | exported | superseded
    created_at: Mapped[str] = _created()
    revision: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": revision}
    __table_args__ = (CheckConstraint(
        "method_class IN ('measured', 'documented', 'storey_count', 'visual_estimate')", name="method_class"),)


class Draft(Base):
    """Unsaved edits of an experiment (autosave, A9): recovered after a crash or a closed tab; never a result and
    never read by a run (runs use saved experiments only)."""
    __tablename__ = "drafts"
    id: Mapped[str] = _id()
    experiment_legacy_id: Mapped[str] = mapped_column(String(160), unique=True)
    base_modified_utc: Mapped[str | None] = mapped_column(String(40))   # the saved version the draft started from
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    updated_at: Mapped[str] = mapped_column(String(40), default=utcnow, onupdate=utcnow)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": revision}


# ------------------------------------------------------------------ technologies and radio profiles

class Technology(Base):
    """A carrier preset of configs/scenarios.yaml (locked) or a custom technology."""
    __tablename__ = "technologies"
    id: Mapped[str] = _id()
    key: Mapped[str] = mapped_column(String(96), unique=True)          # lte_1800, nr_3500, c6g_8000 …
    label: Mapped[str] = mapped_column(String(200))
    generation: Mapped[str] = mapped_column(String(8))                 # 4g | 5g | 6g | custom
    frequency_hz: Mapped[float] = mapped_column(Float)
    bandwidth_hz: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16))                    # deployed | assumed | candidate | custom
    is_preset: Mapped[bool] = mapped_column(Boolean, default=True)
    sources: Mapped[list[Any]] = mapped_column(JSON, default=list)     # registry ids (docs/references.md)
    definition: Mapped[dict[str, Any]] = mapped_column(JSON)           # the preset as bns.app.carriers returns it


class RadioProfile(Base):
    """Radio values of an experiment (bns.app.workspace.RadioSettings) and its new-station template
    (StationTemplate); `locked` for the research baseline."""
    __tablename__ = "radio_profiles"
    id: Mapped[str] = _id()
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    radio: Mapped[dict[str, Any]] = mapped_column(JSON)
    template: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    rx_height_m: Mapped[float | None] = mapped_column(Float)
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = _created()


# ------------------------------------------------------------------ experiments, carriers, stations

class Experiment(Base):
    __tablename__ = "experiments"
    id: Mapped[str] = _id()
    legacy_id: Mapped[str] = mapped_column(String(160), unique=True)   # bns.app.experiments experiment_id
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    study_area_id: Mapped[str | None] = mapped_column(ForeignKey("study_areas.id", ondelete="SET NULL"))
    scene_build_id: Mapped[str | None] = mapped_column(ForeignKey("scene_builds.id", ondelete="SET NULL"))
    radio_profile_id: Mapped[str | None] = mapped_column(ForeignKey("radio_profiles.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(300))
    area: Mapped[str] = mapped_column(String(64))
    variant: Mapped[str] = mapped_column(String(128))
    profile: Mapped[str] = mapped_column(String(16))                   # preview | standard | custom
    cell_size_m: Mapped[float] = mapped_column(Float)
    rays_per_site: Mapped[int] = mapped_column(Integer)
    backend: Mapped[str] = mapped_column(String(8))                    # cpu | gpu
    rx_height_m: Mapped[float] = mapped_column(Float)
    origin: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    notes: Mapped[str] = mapped_column(Text, default="")
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
    legacy_created_utc: Mapped[str | None] = mapped_column(String(40))
    legacy_modified_utc: Mapped[str | None] = mapped_column(String(40))
    source_path: Mapped[str | None] = mapped_column(Text)
    source_sha256: Mapped[str | None] = mapped_column(String(64))
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)      # moved to outputs/experiments/.deleted
    created_at: Mapped[str] = _created()
    updated_at: Mapped[str] = mapped_column(String(40), default=utcnow, onupdate=utcnow)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": revision}
    __table_args__ = (CheckConstraint("profile IN ('preview', 'standard', 'custom')", name="profile"),
                      CheckConstraint("backend IN ('cpu', 'gpu')", name="backend"))

    carriers: Mapped[list[ExperimentTechnology]] = relationship(
        back_populates="experiment", cascade="all, delete-orphan", order_by="ExperimentTechnology.ordinal")
    stations: Mapped[list[Station]] = relationship(
        back_populates="experiment", cascade="all, delete-orphan", order_by="Station.ordinal")


class ExperimentTechnology(Base):
    """A carrier of an experiment (bns.app.carriers dict): a preset or a custom/added carrier."""
    __tablename__ = "experiment_technologies"
    id: Mapped[str] = _id()
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    technology_id: Mapped[str | None] = mapped_column(ForeignKey("technologies.id", ondelete="RESTRICT"))
    carrier_key: Mapped[str] = mapped_column(String(96))               # nr_3500, nr_3500.f3550b100
    ordinal: Mapped[int] = mapped_column(Integer)
    label: Mapped[str | None] = mapped_column(String(200))
    frequency_hz: Mapped[float] = mapped_column(Float)
    bandwidth_hz: Mapped[float] = mapped_column(Float)
    selected: Mapped[bool] = mapped_column(Boolean, default=True)
    added: Mapped[bool] = mapped_column(Boolean, default=False)
    custom: Mapped[bool] = mapped_column(Boolean, default=False)
    gas: Mapped[str | None] = mapped_column(String(16))                # tabulated | p676 | omitted (old runs)
    definition: Mapped[dict[str, Any]] = mapped_column(JSON)           # the carrier dict exactly as stored
    __table_args__ = (UniqueConstraint("experiment_id", "carrier_key"),)

    experiment: Mapped[Experiment] = relationship(back_populates="carriers")


class Station(Base):
    """bns.app.workspace.Station; scene coordinates in metres plus WGS84 for the map."""
    __tablename__ = "stations"
    id: Mapped[str] = _id()
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    station_key: Mapped[str] = mapped_column(String(64))               # S1, BS-01
    ordinal: Mapped[int] = mapped_column(Integer)
    x_m: Mapped[float] = mapped_column(Float)
    y_m: Mapped[float] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    lat: Mapped[float | None] = mapped_column(Float)
    antenna_height_m: Mapped[float] = mapped_column(Float)
    mount: Mapped[str] = mapped_column(String(16))                     # rooftop | hypothetical
    tx_power_dbm: Mapped[float] = mapped_column(Float)
    pattern: Mapped[str] = mapped_column(String(32))
    sectors: Mapped[int] = mapped_column(Integer)
    azimuth_deg: Mapped[float] = mapped_column(Float)
    downtilt_deg: Mapped[float] = mapped_column(Float)
    building_key: Mapped[str | None] = mapped_column(String(128))
    roof_height_m: Mapped[float | None] = mapped_column(Float)
    height_category: Mapped[str | None] = mapped_column(String(16))
    meets_site_rule: Mapped[bool | None] = mapped_column(Boolean)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    origin: Mapped[str] = mapped_column(String(32), default="manual")
    antenna_position: Mapped[str] = mapped_column(String(32), default="rule")
    source_run: Mapped[str | None] = mapped_column(String(300))
    carriers_mode: Mapped[str] = mapped_column(String(8), default="all")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": revision}
    __table_args__ = (UniqueConstraint("experiment_id", "station_key"),
                      CheckConstraint("carriers_mode IN ('all', 'explicit')", name="carriers_mode"),
                      CheckConstraint("mount IN ('rooftop', 'hypothetical')", name="mount"))

    experiment: Mapped[Experiment] = relationship(back_populates="stations")
    carriers: Mapped[list[StationCarrier]] = relationship(
        back_populates="station", cascade="all, delete-orphan", order_by="StationCarrier.ordinal")


class StationCarrier(Base):
    """bns.app.workspace.StationCarrier: only for stations with carriers_mode 'explicit'."""
    __tablename__ = "station_carriers"
    id: Mapped[str] = _id()
    station_id: Mapped[str] = mapped_column(ForeignKey("stations.id", ondelete="CASCADE"), index=True)
    carrier_key: Mapped[str] = mapped_column(String(96))
    ordinal: Mapped[int] = mapped_column(Integer)
    tx_power_dbm: Mapped[float] = mapped_column(Float)
    pattern: Mapped[str] = mapped_column(String(32))
    sectors: Mapped[int] = mapped_column(Integer)
    azimuth_deg: Mapped[float] = mapped_column(Float)
    downtilt_deg: Mapped[float] = mapped_column(Float)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (UniqueConstraint("station_id", "carrier_key"),)

    station: Mapped[Station] = relationship(back_populates="carriers")


# ------------------------------------------------------------------ runs and results (immutable)

class Run(Base):
    """An immutable run folder: its recorded files' checksums and a verbatim copy of the manifest."""
    __tablename__ = "runs"
    id: Mapped[str] = _id()
    run_key: Mapped[str] = mapped_column(String(300), unique=True)      # the folder name
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)
    experiment_id: Mapped[str | None] = mapped_column(ForeignKey("experiments.id", ondelete="SET NULL"), index=True)
    legacy_experiment_id: Mapped[str | None] = mapped_column(String(160), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    source: Mapped[str] = mapped_column(String(16))                    # workspace | script
    manifest_generation: Mapped[str] = mapped_column(String(32))
    mode_folder: Mapped[str] = mapped_column(String(32))
    path: Mapped[str] = mapped_column(Text)                             # relative to the project root
    area: Mapped[str | None] = mapped_column(String(64))
    variant: Mapped[str | None] = mapped_column(String(128))
    profile: Mapped[str | None] = mapped_column(String(32))
    backend: Mapped[str | None] = mapped_column(String(16))
    created_utc: Mapped[str | None] = mapped_column(String(40), index=True)
    classification: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    classification_result: Mapped[str | None] = mapped_column(String(80))
    scene_fingerprint: Mapped[str | None] = mapped_column(String(64))
    engine_versions: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    manifest: Mapped[dict[str, Any]] = mapped_column(JSON)              # verbatim snapshot
    manifest_sha256: Mapped[str] = mapped_column(String(64))
    summary_sha256: Mapped[str | None] = mapped_column(String(64))
    arrays_sha256: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="completed")   # completed | invalid
    invalid_reason: Mapped[str | None] = mapped_column(Text)
    imported_at: Mapped[str] = _created()


class ResultGrid(Base):
    __tablename__ = "result_grids"
    id: Mapped[str] = _id()
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    carrier_key: Mapped[str] = mapped_column(String(96))
    layer: Mapped[str] = mapped_column(String(64))
    array_key: Mapped[str] = mapped_column(String(200))                 # key in the run's array file
    ny: Mapped[int] = mapped_column(Integer)
    nx: Mapped[int] = mapped_column(Integer)
    source_dtype: Mapped[str] = mapped_column(String(16))
    cell_size_m: Mapped[float] = mapped_column(Float)
    x0: Mapped[float] = mapped_column(Float)
    y0: Mapped[float] = mapped_column(Float)
    crs: Mapped[str] = mapped_column(Text)
    unit: Mapped[str] = mapped_column(String(16))
    nodata: Mapped[str] = mapped_column(String(120))
    sha256: Mapped[str] = mapped_column(String(64))                     # of the recorded array bytes
    __table_args__ = (UniqueConstraint("run_id", "carrier_key", "layer"),)


class ResultMetric(Base):
    __tablename__ = "result_metrics"
    id: Mapped[str] = _id()
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    carrier_key: Mapped[str] = mapped_column(String(96))
    key: Mapped[str] = mapped_column(String(80))
    value: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(24), default="")
    __table_args__ = (UniqueConstraint("run_id", "carrier_key", "key"),)


class ResultDistribution(Base):
    __tablename__ = "result_distributions"
    id: Mapped[str] = _id()
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    carrier_key: Mapped[str] = mapped_column(String(96))
    metric: Mapped[str] = mapped_column(String(32))
    points: Mapped[dict[str, Any]] = mapped_column(JSON)                # {x: [...], f: [...], n, non_finite}
    method: Mapped[str] = mapped_column(String(120))
    __table_args__ = (UniqueConstraint("run_id", "carrier_key", "metric"),)


class PlanningResult(Base):
    __tablename__ = "planning_results"
    id: Mapped[str] = _id()
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    carrier_key: Mapped[str] = mapped_column(String(96))
    algorithm: Mapped[str] = mapped_column(String(32), default="greedy_sinr")
    target: Mapped[float | None] = mapped_column(Float)
    target_reached: Mapped[bool | None] = mapped_column(Boolean)
    selected: Mapped[list[Any]] = mapped_column(JSON, default=list)
    curve: Mapped[list[Any]] = mapped_column(JSON, default=list)        # coverage after each addition
    sites_per_km2: Mapped[float | None] = mapped_column(Float)
    stopped_because: Mapped[str | None] = mapped_column(Text)
    stop_explanation: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (UniqueConstraint("run_id", "carrier_key", "algorithm"),)


class ValidationResult(Base):
    __tablename__ = "validation_results"
    id: Mapped[str] = _id()
    folder: Mapped[str] = mapped_column(String(300), index=True)        # outputs/validation/<folder>
    carrier_key: Mapped[str] = mapped_column(String(96))
    model: Mapped[str] = mapped_column(String(8))                       # UMa | UMi
    los_state: Mapped[str] = mapped_column(String(8))                   # LOS | NLOS | all
    rmse_db: Mapped[float | None] = mapped_column(Float)
    mean_error_db: Mapped[float | None] = mapped_column(Float)
    n_points: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(32))                     # sionna_vs_tr38901 | matlab
    summary_sha256: Mapped[str] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint("folder", "carrier_key", "model", "los_state", "source"),)


# ------------------------------------------------------------------ jobs and events

class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = _id()
    kind: Mapped[str] = mapped_column(String(32))                       # workspace_run
    state: Mapped[str] = mapped_column(String(16), index=True)
    experiment_id: Mapped[str | None] = mapped_column(ForeignKey("experiments.id", ondelete="SET NULL"), index=True)
    legacy_experiment_id: Mapped[str | None] = mapped_column(String(160))
    request: Mapped[dict[str, Any]] = mapped_column(JSON)               # immutable input
    input_hash: Mapped[str] = mapped_column(String(64), index=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True)
    legacy_folder: Mapped[str | None] = mapped_column(Text)              # outputs/app_runs/workspace/<id>
    pid: Mapped[int | None] = mapped_column(Integer)
    process_started_utc: Mapped[str | None] = mapped_column(String(40))
    owner: Mapped[str | None] = mapped_column(String(64))                # server instance supervising it
    heartbeat_at: Mapped[str | None] = mapped_column(String(40))
    progress_done: Mapped[int] = mapped_column(Integer, default=0)
    progress_total: Mapped[int] = mapped_column(Integer, default=0)
    committed: Mapped[int] = mapped_column(Integer, default=0)
    retries: Mapped[int] = mapped_column(Integer, default=0)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    output_run_key: Mapped[str | None] = mapped_column(String(300))
    resumed_from: Mapped[str | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))
    error: Mapped[str | None] = mapped_column(Text)
    cancel_requested_at: Mapped[str | None] = mapped_column(String(40))
    # a scheduled job (A17) is not started before this time (UTC); null = as soon as nothing else runs
    not_before: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[str] = _created()
    started_at: Mapped[str | None] = mapped_column(String(40))
    finished_at: Mapped[str | None] = mapped_column(String(40))
    revision: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": revision}
    __table_args__ = (CheckConstraint(
        "state IN ('queued', 'running', 'cancelling', 'completed', 'failed', 'cancelled', 'interrupted')",
        name="state"),
        # one job per legacy run folder (adoption of Streamlit-started runs stays idempotent on its own)
        Index("ux_jobs_legacy_folder", "legacy_folder", unique=True),
        Index("ix_jobs_created_at", "created_at"))


class JobEvent(Base):
    __tablename__ = "job_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    ts: Mapped[str] = _created()
    type: Mapped[str] = mapped_column(String(32))                       # state, progress, attempt, log, error
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class JobCheckpoint(Base):
    __tablename__ = "job_checkpoints"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    ts: Mapped[str] = _created()
    traces_committed: Mapped[int] = mapped_column(Integer, default=0)
    cached: Mapped[int] = mapped_column(Integer, default=0)
    to_trace: Mapped[int] = mapped_column(Integer, default=0)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class Event(Base):
    """The server-sent event stream: one sequence for every topic (Last-Event-ID replays from here).
    Not the source of truth: every event describes a change already committed elsewhere."""
    __tablename__ = "events"
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[str] = _created()
    topic: Mapped[str] = mapped_column(String(32), index=True)          # job, run, experiment, artifact, system
    type: Mapped[str] = mapped_column(String(48))
    entity_id: Mapped[str | None] = mapped_column(String(300))
    revision: Mapped[int | None] = mapped_column(Integer)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


# ------------------------------------------------------------------ cache index, artifacts, imports

class PathgainCacheEntry(Base):
    """Index of data/cache/pathgain (the content-addressed cache of bns.simulation.cache); key = the core's key."""
    __tablename__ = "pathgain_cache"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    path: Mapped[str] = mapped_column(Text)
    bytes: Mapped[int] = mapped_column(Integer)
    npz_sha256: Mapped[str | None] = mapped_column(String(64))
    scene_fingerprint: Mapped[str | None] = mapped_column(String(64), index=True)
    frequency_hz: Mapped[float | None] = mapped_column(Float)
    rays_per_site: Mapped[int | None] = mapped_column(Integer)
    cell_size_m: Mapped[float | None] = mapped_column(Float)
    engine_variant: Mapped[str | None] = mapped_column(String(64))
    seconds: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[str | None] = mapped_column(String(40))
    last_used_at: Mapped[str | None] = mapped_column(String(40))


class Artifact(Base):
    __tablename__ = "artifacts"
    id: Mapped[str] = _id()
    kind: Mapped[str] = mapped_column(String(32))
    path: Mapped[str] = mapped_column(Text)
    filename: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(100))
    bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    state: Mapped[str] = mapped_column(String(16), default="published")
    created_at: Mapped[str] = _created()


class ImportRecord(Base):
    """One legacy file read by a migration (idempotence: the same path and SHA-256 is never imported twice)."""
    __tablename__ = "import_records"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    path: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(32))
    entity: Mapped[str | None] = mapped_column(String(32))
    entity_id: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(16))                     # imported | skipped | unsupported | error
    message: Mapped[str] = mapped_column(Text, default="")
    migration_id: Mapped[str] = mapped_column(String(36), index=True)
    imported_at: Mapped[str] = _created()
    __table_args__ = (Index("ix_import_records_path_sha", "path", "sha256"),)


# ------------------------------------------------------------------ roadmap, references, reports, settings

class RoadmapStage(Base):
    __tablename__ = "roadmap_stages"
    id: Mapped[str] = _id()
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    stage: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(Text)
    purpose: Mapped[str | None] = mapped_column(Text)
    period: Mapped[str | None] = mapped_column(String(64))
    items: Mapped[list[Any]] = mapped_column(JSON, default=list)
    linked_metrics: Mapped[list[Any]] = mapped_column(JSON, default=list)
    source_sha256: Mapped[str | None] = mapped_column(String(64))


class Reference(Base):
    __tablename__ = "references"
    id: Mapped[str] = _id()
    key: Mapped[str] = mapped_column(String(80), unique=True)           # registry id of docs/references.md
    title: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    clause: Mapped[str | None] = mapped_column(Text)
    licence: Mapped[str | None] = mapped_column(Text)
    checked: Mapped[str | None] = mapped_column(Text)


class ParameterSource(Base):
    __tablename__ = "parameter_sources"
    id: Mapped[str] = _id()
    entity: Mapped[str] = mapped_column(String(64))                     # radio_system, scenario
    field: Mapped[str] = mapped_column(String(96))
    reference_key: Mapped[str] = mapped_column(String(80))
    __table_args__ = (UniqueConstraint("entity", "field", "reference_key"),)


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[str] = _id()
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    language: Mapped[str] = mapped_column(String(4))
    sections: Mapped[list[Any]] = mapped_column(JSON, default=list)
    format: Mapped[str] = mapped_column(String(16))
    artifact_id: Mapped[str | None] = mapped_column(ForeignKey("artifacts.id", ondelete="SET NULL"))
    run_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    created_at: Mapped[str] = _created()


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSON)
    updated_at: Mapped[str] = mapped_column(String(40), default=utcnow, onupdate=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[str] = _created()
    entity: Mapped[str] = mapped_column(String(32), index=True)
    entity_id: Mapped[str] = mapped_column(String(300), index=True)
    action: Mapped[str] = mapped_column(String(16))                     # create | update | delete | import
    revision: Mapped[int | None] = mapped_column(Integer)
    diff: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    actor: Mapped[str] = mapped_column(String(64), default="local")


class ChangeJournal(Base):
    """Every committed change in order (the boundary for a future sync; no sync server exists)."""
    __tablename__ = "change_journal"
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[str] = mapped_column(String(300))
    op: Mapped[str] = mapped_column(String(16))
    revision: Mapped[int | None] = mapped_column(Integer)
    ts: Mapped[str] = _created()
    synced_at: Mapped[str | None] = mapped_column(String(40))
