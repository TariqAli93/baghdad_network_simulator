"""Settings of the local web studio, from the environment (no settings file is required).

The server binds to the loopback interface only: the studio is a local application, and its API
starts processes and writes files. Port 8501 stays reserved for the legacy Streamlit application
during the migration.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from bns.runtime import PROJECT_ROOT

DEFAULT_PORT = 8600
STREAMLIT_PORT = 8501
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")


class SettingsError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    root: Path = PROJECT_ROOT
    host: str = "127.0.0.1"
    port: int = DEFAULT_PORT
    data_dir: Path = PROJECT_ROOT / "outputs" / "studio"          # database and job state (git-ignored)
    static_dir: Path = PROJECT_ROOT / "frontend" / "dist"         # the compiled Vue application
    tiles_dir: Path = PROJECT_ROOT / "data" / "tiles"             # offline map archives (*.pmtiles)
    extra_hosts: tuple[str, ...] = ()        # tests ("testserver"); never a public name
    dev_origins: tuple[str, ...] = ()        # the Vite development server, when used
    max_upload_bytes: int = 200 * 1024 * 1024
    session_token: str = field(default="", compare=False)

    def __post_init__(self):
        if self.host not in LOOPBACK_HOSTS:
            raise SettingsError(f"The studio binds to the loopback interface only, not {self.host!r}")
        if not 1024 <= int(self.port) <= 65535:
            raise SettingsError(f"Not a usable port: {self.port}")
        if int(self.port) == STREAMLIT_PORT:
            raise SettingsError(f"Port {STREAMLIT_PORT} is reserved for the Streamlit application")

    @property
    def allowed_hosts(self) -> set[str]:
        return {"127.0.0.1", "localhost", "[::1]", "::1", *self.extra_hosts}

    @property
    def allowed_origins(self) -> set[str]:
        own = {f"http://{h}:{self.port}" for h in ("127.0.0.1", "localhost", "[::1]")}
        return own | set(self.dev_origins)

    @property
    def database_path(self) -> Path:
        return self.data_dir / "bns.sqlite"

    @classmethod
    def from_env(cls, **overrides) -> Settings:
        env = os.environ
        values: dict = {}
        if env.get("BNS_STUDIO_PORT"):
            values["port"] = int(env["BNS_STUDIO_PORT"])
        if env.get("BNS_STUDIO_HOST"):
            values["host"] = env["BNS_STUDIO_HOST"]
        if env.get("BNS_STUDIO_DATA"):
            values["data_dir"] = Path(env["BNS_STUDIO_DATA"])
        if env.get("BNS_STUDIO_TILES"):
            values["tiles_dir"] = Path(env["BNS_STUDIO_TILES"])
        if env.get("BNS_STUDIO_STATIC"):
            values["static_dir"] = Path(env["BNS_STUDIO_STATIC"])
        if env.get("BNS_STUDIO_DEV_ORIGIN"):
            values["dev_origins"] = tuple(o.strip() for o in env["BNS_STUDIO_DEV_ORIGIN"].split(",") if o.strip())
        values.update(overrides)
        return cls(**values)
