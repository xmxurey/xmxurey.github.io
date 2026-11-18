"""Shared helpers for the T02 tests (stdlib only). Everything lives in tempfile dirs."""
import hashlib
import io
import os
import re
import shutil
import stat
import subprocess
import tarfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HUGO_V = "0.170.1"


def arch_names():
    m = os.uname().machine
    if m == "x86_64":
        return "amd64", "AMD64"
    if m in ("aarch64", "arm64"):
        return "arm64", "ARM64"
    raise AssertionError("unsupported test host arch " + m)


def make_site_copy(dst, versions_text=None):
    """Copy scripts/, tools/ (and Makefile) into dst so a modified versions.env can be used."""
    for name in ("scripts", "tools"):
        shutil.copytree(os.path.join(ROOT, name), os.path.join(dst, name))
    shutil.copy(os.path.join(ROOT, "Makefile"), dst)
    if versions_text is not None:
        with open(os.path.join(dst, "tools/versions.env"), "w") as f:
            f.write(versions_text)


def versions_with(sha_amd64, sha_arm64):
    with open(os.path.join(ROOT, "tools/versions.env")) as f:
        text = f.read()
    text = re.sub(r"(?m)^HUGO_SHA256_LINUX_AMD64=.*$", "HUGO_SHA256_LINUX_AMD64=" + sha_amd64, text)
    text = re.sub(r"(?m)^HUGO_SHA256_LINUX_ARM64=.*$", "HUGO_SHA256_LINUX_ARM64=" + sha_arm64, text)
    return text


def fake_tarball(path, body=b"#!/bin/sh\necho fake-hugo v%s\n" % HUGO_V.encode()):
    """Write a hugo-release-shaped tarball (top-level `hugo`) and return its sha256."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        ti = tarfile.TarInfo("hugo")
        ti.size = len(body)
        ti.mode = 0o755
        tf.addfile(ti, io.BytesIO(body))
    data = buf.getvalue()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return hashlib.sha256(data).hexdigest()


def make_fake_source(base_dir, body=None):
    """Create release-layout fake source for both archs; return the sha of the amd64 and arm64 tarballs."""
    shas = {}
    for arch in ("amd64", "arm64"):
        p = os.path.join(base_dir, "v%s" % HUGO_V, "hugo_extended_%s_linux-%s.tar.gz" % (HUGO_V, arch))
        kw = {} if body is None else {"body": body + arch.encode()}
        shas[arch] = fake_tarball(p, **kw)
    return shas


def fake_uname_dir(d, sysname, machine):
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "uname")
    with open(p, "w") as f:
        f.write(
            '#!/bin/sh\n'
            'out=""\n'
            'for a in "$@"; do case "$a" in\n'
            '  -s) out="$out %s";; -m) out="$out %s";; -p) out="$out %s";; -o) out="$out %s";;\n'
            '  -a) out="$out %s host 1 1 %s %s";; -r) out="$out 1.0";; -n) out="$out host";; -v) out="$out 1";;\n'
            'esac; done\n'
            '[ -z "$out" ] && out="%s"\n'
            'echo $out\n' % (sysname, machine, machine, sysname, sysname, machine, machine, sysname)
        )
    os.chmod(p, 0o755)
    return d


def run_script(cwd, tools_dir, base=None, path_prefix=None, extra_env=None):
    env = dict(os.environ)
    env["TOOLS_DIR"] = tools_dir
    env.pop("HUGO_DOWNLOAD_BASE", None)
    if base is not None:
        env["HUGO_DOWNLOAD_BASE"] = base
    if path_prefix:
        env["PATH"] = path_prefix + os.pathsep + env["PATH"]
    if extra_env:
        env.update(extra_env)
    return subprocess.run(["sh", "scripts/fetch_tools.sh"], cwd=cwd, env=env,
                          capture_output=True, text=True, timeout=900)


def sha256_file(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def git_status():
    return subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout


def versions_lines():
    with open(os.path.join(ROOT, "tools/versions.env")) as f:
        return f.read().splitlines()
