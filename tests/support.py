"""Shared test support: locate pinned tools, copy the site, build into temp dirs."""
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

_IGNORED = ("public", "public.next", "resources", ".tools", ".git", "__pycache__")


# What an outer `make test` hands its children.  MAKEFLAGS carries command-line variables
# such as TOOLS_DIR=/x, which beat both the environment and a nested make's defaults.
_OUTER_MAKE = ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "TOOLS_DIR")


def make_env(**overrides) -> dict:
    """Environment for a test's `make` (or make-driven) subprocess: os.environ without the
    outer make's state, plus `overrides` (a value of None removes the key).  The one exit
    point for this: every helper that starts make uses it."""
    env = {k: v for k, v in os.environ.items() if k not in _OUTER_MAKE}
    for k, v in overrides.items():
        if v is None:
            env.pop(k, None)
        else:
            env[k] = v
    return env


def _versions():
    out = {}
    for line in (ROOT / "tools" / "versions.env").read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def tools_dir() -> Path:
    p = Path(os.environ.get("TOOLS_DIR") or ".tools")
    return p if p.is_absolute() else ROOT / p


def hugo_bin() -> Path:
    path = tools_dir() / "hugo" / _versions()["HUGO_VERSION"] / "hugo"
    if not (path.is_file() and os.access(path, os.X_OK)):
        raise AssertionError("找不到 Hugo: %s，请先运行 make tools" % path)
    return path


def pagefind_cmd() -> list:
    py = tools_dir() / "py" / "bin" / "python"
    if not (py.is_file() and os.access(py, os.X_OK)):
        raise AssertionError("找不到 Python 工具环境: %s，请先运行 make tools" % py)
    probe = subprocess.run([str(py), "-m", "pagefind", "--version"],
                           capture_output=True, text=True)
    if probe.returncode != 0:
        last = (probe.stderr.strip().splitlines() or ["（stderr 为空）"])[-1]
        raise AssertionError("pagefind 无法运行（%s -m pagefind --version 退出码 %d：%s），"
                             "请先运行 make tools" % (py, probe.returncode, last))
    return [str(py), "-m", "pagefind"]


def copy_site(dst: Path) -> Path:
    dst = Path(dst)
    shutil.copytree(ROOT, dst, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns(*_IGNORED))
    return dst


def build(site: Path, dest: Path, *args: str) -> subprocess.CompletedProcess:
    if Path(site).resolve() == ROOT:
        raise AssertionError("build() 不能以仓库根为源；先 copy_site")
    return subprocess.run(
        [str(hugo_bin()), "--source", str(site), "--destination", str(dest), *args],
        capture_output=True, text=True)
