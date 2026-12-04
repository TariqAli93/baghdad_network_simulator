"""The delivery archive ships a verified frontend build, so the student needs neither Node.js nor pnpm."""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def dist(monkeypatch):
    module = _load("make_distribution_test", ROOT / "scripts" / "make_distribution.py")
    yield module
    monkeypatch.delitem(sys.modules, "make_distribution_test", raising=False)


@pytest.fixture
def launch(monkeypatch):
    module = _load("launcher_dist_test", ROOT / "scripts" / "launcher.py")
    monkeypatch.delenv("BNS_STUDIO_STATIC", raising=False)
    yield module
    monkeypatch.delitem(sys.modules, "launcher_dist_test", raising=False)


SOURCES = {
    "frontend/package.json": b'{"name": "atlas"}\n',
    "frontend/vite.config.ts": b"export default {}\n",
    "frontend/src/main.ts": b"console.log('atlas')\r\n",
    "frontend/public/favicon.svg": b"<svg/>",
    "README.md": b"not part of the frontend\n",
}


def _fake_build(frontend: Path) -> None:
    (frontend / "dist" / "assets").mkdir(parents=True)
    (frontend / "dist" / "index.html").write_bytes(b"<html>atlas</html>")
    (frontend / "dist" / "assets" / "app.js").write_bytes(b"console.log(1)")
    (frontend / "tsconfig.app.tsbuildinfo").write_bytes(b"{}")     # build caches are not inputs


def _unpack(files: dict[str, bytes], root: Path) -> None:
    for name, data in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def test_packaged_build_is_accepted_by_the_extracted_launcher(dist, launch, tmp_path):
    built = dist.package_frontend(SOURCES, build=_fake_build)
    assert set(built) == {"frontend/dist/index.html", "frontend/dist/assets/app.js", "frontend/dist/.bns-build"}
    _unpack({**SOURCES, **built}, tmp_path)
    launch.configure_root(tmp_path)
    assert launch.built_frontend()


def test_stamp_is_taken_from_the_archived_sources_not_the_working_tree(dist, launch, tmp_path):
    built = dist.package_frontend(SOURCES, build=_fake_build)
    _unpack({**SOURCES, **built, "frontend/src/main.ts": b"changed after packaging"}, tmp_path)
    launch.configure_root(tmp_path)
    assert not launch.built_frontend()


def test_a_build_that_changes_its_sources_is_refused(dist):
    def touching(frontend: Path) -> None:
        _fake_build(frontend)
        (frontend / "src" / "main.ts").write_bytes(b"rewritten by the build")

    with pytest.raises(dist.DistributionError, match="changed its own sources"):
        dist.package_frontend(SOURCES, build=touching)


def test_a_build_without_index_is_refused(dist):
    with pytest.raises(dist.DistributionError, match="index.html"):
        dist.package_frontend(SOURCES, build=lambda frontend: (frontend / "dist").mkdir())


@pytest.mark.skipif(sys.platform != "win32" or shutil.which("py") is None, reason="needs Windows and the py launcher")
@pytest.mark.parametrize("git,args,expected", [
    (False, [], []),                       # delivery archive: double-click starts the built application
    (True, [], ["--dev"]),                 # developer checkout: double-click keeps Vite dev mode
    (True, ["--check"], ["--check"]),      # explicit arguments always keep their meaning
    (False, ["--dev"], ["--dev"]),
])
def test_start_bat_defaults_to_dev_mode_only_in_a_git_checkout(tmp_path, git, args, expected):
    probe = subprocess.run(["py", "-3.13", "-c", "pass"], capture_output=True, check=False)
    if probe.returncode != 0:
        pytest.skip("Python 3.13 is not available through the py launcher")
    shutil.copy2(ROOT / "start.bat", tmp_path / "start.bat")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "launcher.py").write_text(
        "import json, pathlib, sys\n"
        "pathlib.Path(__file__).with_name('argv.json').write_text(json.dumps(sys.argv[1:]))\n",
        encoding="utf-8")
    if git:
        (tmp_path / ".git").mkdir()
    # full path: NoDefaultCurrentDirectoryInExePath (set by some shells) hides the current folder from cmd
    result = subprocess.run(["cmd.exe", "/d", "/c", str(tmp_path / "start.bat"), *args], cwd=tmp_path,
                            stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=120, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads((tmp_path / "scripts" / "argv.json").read_text(encoding="utf-8")) == expected
