"""Online check (needs network): every `uses:` in the repo-root workflows is
pinned to the commit SHA that its `# vX.Y.Z` comment names upstream.

Run: make verify-pins   (= $PY -m tests.online_action_pins; not collected by `make test`)
     $PY -m tests.online_action_pins PATH...   check other workflow files/dirs instead

The expected SHA comes from
    git ls-remote https://github.com/<owner>/<repo> refs/tags/<tag> 'refs/tags/<tag>^{}'
using the peeled `^{}` line when present, else the tag line.

Only `.github/workflows/` at the repository root is checked: GitHub runs nothing
else, and vendored theme workflows (themes/*/.github/) are not ours to pin.

Exit status: 0 all pins verified; 1 any `uses:` missing, malformed, unresolvable
or mismatched (each one is listed); 2 bad arguments or unreadable workflow.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
USES_LINE = re.compile(r"^\s*(?:-\s+)?uses:\s*(?P<ref>\S+)(?P<rest>.*)$")
PINNED = re.compile(
    r"^(?P<repo>[\w.-]+/[\w.-]+)(?:/[\w./-]+)?@(?P<sha>[0-9a-f]{40})$")
VERSION_COMMENT = re.compile(r"^\s+#\s+(?P<tag>v\d+\.\d+\.\d+)\s*$")


def workflow_files(directory):
    """Workflow files directly in `directory` (not recursive, like GitHub)."""
    return sorted(p for p in Path(directory).iterdir()
                  if p.is_file() and p.suffix in (".yml", ".yaml"))


def default_workflows():
    return workflow_files(ROOT / ".github" / "workflows")


def ls_remote(repo, tag):
    """Raw `git ls-remote` output for the tag and its peeled form."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    r = subprocess.run(
        ["git", "ls-remote", "https://github.com/%s" % repo,
         "refs/tags/%s" % tag, "refs/tags/%s^{}" % tag],
        capture_output=True, text=True, timeout=120, env=env)
    if r.returncode != 0:
        last = (r.stderr.strip().splitlines() or ["（stderr 为空）"])[-1]
        raise RuntimeError("git ls-remote 失败（退出码 %d）：%s" % (r.returncode, last))
    return r.stdout


def expected_sha(ls_remote_output, tag):
    refs = {}
    for line in ls_remote_output.splitlines():
        parts = line.split("\t")
        if len(parts) == 2:
            refs[parts[1]] = parts[0]
    return refs.get("refs/tags/%s^{}" % tag) or refs.get("refs/tags/%s" % tag)


def _yaml_uses_count(data):
    count = 0
    jobs = data.get("jobs") if isinstance(data, dict) else None
    for job in (jobs or {}).values():
        if isinstance(job, dict):
            count += "uses" in job
            count += sum(1 for s in job.get("steps") or [] if isinstance(s, dict) and "uses" in s)
    return count


def check_file(path, ls_remote=ls_remote, on_ok=None):
    """Return a list of problem descriptions for one workflow file (empty = ok).
    `on_ok(message)` is called for each verified pin."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    problems = []
    lines = []
    for lineno, line in enumerate(text.splitlines(), 1):
        m = USES_LINE.match(line)
        if m:
            lines.append((lineno, line.strip(), m.group("ref"), m.group("rest")))

    if _yaml_uses_count(yaml.safe_load(text)) != len(lines):
        problems.append("%s: 有 uses: 没有单独成行，无法核对版本注释" % path)

    for lineno, shown, ref, rest in lines:
        where = "%s:%d: %s" % (path, lineno, shown)
        pin = PINNED.match(ref)
        if not pin:
            problems.append("%s -- 不是 owner/repo@<40 位 SHA>" % where)
            continue
        comment = VERSION_COMMENT.match(rest)
        if not comment:
            problems.append("%s -- 缺少 # vX.Y.Z 版本注释" % where)
            continue
        repo, sha, tag = pin.group("repo"), pin.group("sha"), comment.group("tag")
        try:
            want = expected_sha(ls_remote(repo, tag), tag)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            problems.append("%s -- 无法查询上游: %s" % (where, exc))
            continue
        if want is None:
            problems.append("%s -- 上游没有 tag %s" % (where, tag))
        elif want != sha:
            problems.append("%s -- %s 上游是 %s" % (where, tag, want))
        elif on_ok:
            on_ok("%s:%d: %s@%s = %s" % (path, lineno, repo, sha, tag))
    if not lines:
        problems.append("%s: 没有任何 uses:" % path)
    return problems


def main(argv):
    targets = [] if argv else default_workflows()
    for arg in argv:
        p = Path(arg)
        if p.is_dir():
            targets += workflow_files(p)
        elif p.is_file():
            targets.append(p)
        else:
            print("找不到工作流: %s" % p, file=sys.stderr)
            return 2
    if not targets:
        print("没有可核对的工作流文件", file=sys.stderr)
        return 2
    problems = []
    for path in targets:
        try:
            problems += check_file(path, on_ok=lambda m: print("ok   %s" % m))
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
            print("无法读取 %s: %s" % (path, type(exc).__name__), file=sys.stderr)
            return 2
    for p in problems:
        print("FAIL %s" % p)
    print("共 %d 个问题" % len(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
