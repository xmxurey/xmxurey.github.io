#!/bin/sh
# 获取并校验本地工具：Hugo extended 二进制，以及装有 pagefind、PyYAML 的 Python 环境。
#
# 环境变量：
#   TOOLS_DIR           工具目录，默认 .tools（相对于当前目录）。本脚本只写这个目录。
#   HUGO_DOWNLOAD_BASE  Hugo 下载源，默认 GitHub releases；只给测试改成 file:// 假源用。
# 版本与校验和只读 tools/versions.env 和 tools/requirements.txt（相对于本脚本所在仓库）。
# 平台判断、版本清单解析、sha256 计算与版本匹配在 scripts/tools_lib.sh，与 build.sh 共用。
#
# 退出码：0 成功；1 下载或校验失败；2 平台不支持（含 Python 低于 3.11）。
#
# 不变量：
#   - Hugo 只有 sha256 与 versions.env 一致才会落位：临时目录 → 校验 → 写标记 → mv。
#     校验不符直接失败，不回退到任何其他版本。
#   - Python 环境直接建在最终路径（venv 不能搬家），标记文件最后写；没有标记就整个重建。
set -u

ROOT=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd) || exit 1
TOOLS_DIR=${TOOLS_DIR:-.tools}
HUGO_DOWNLOAD_BASE=${HUGO_DOWNLOAD_BASE:-https://github.com/gohugoio/hugo/releases/download}
VERSIONS_FILE=$ROOT/tools/versions.env
REQUIREMENTS_FILE=$ROOT/tools/requirements.txt

say() { printf 'fetch_tools: %s\n' "$*"; }
err() { printf 'fetch_tools: %s\n' "$*" >&2; }
fail() { err "$*"; exit 1; }
unsupported() { err "$*"; exit 2; }

. "$ROOT/scripts/tools_lib.sh" || exit 1

# ---- 1. 平台（在写任何东西之前判断） ---------------------------------------
tools_platform ||
  unsupported "不支持的平台：$(uname -s 2>/dev/null) $(uname -m 2>/dev/null)（本地工具只支持 Linux x86_64 和 arm64）"
PLAT=$TOOLS_PLAT
SHA_KEY=$TOOLS_SHA_KEY

command -v python3 >/dev/null 2>&1 || unsupported "找不到 python3（需要 Python 3.11 及以上），平台不支持"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' ||
  unsupported "需要 Python 3.11 及以上（用到 tomllib），当前 python3 版本过低，平台不支持"

# 从这里起，任何非 0 退出（包括 set -u 触发的）都归为 1，并清理临时目录。
STAGE=
cleanup() {
  rc=$?
  if [ -n "$STAGE" ]; then rm -rf -- "$STAGE"; fi
  if [ "$rc" -ne 0 ]; then exit 1; fi
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

# ---- 读版本清单（按文本解析，不 source，不执行其中内容） --------------------
[ -r "$VERSIONS_FILE" ] || fail "读不到 $VERSIONS_FILE"
[ -r "$REQUIREMENTS_FILE" ] || fail "读不到 $REQUIREMENTS_FILE"
read_versions "$VERSIONS_FILE" "$SHA_KEY"

# ---- 2. Hugo ------------------------------------------------------------------
HUGO_DIR=$TOOLS_DIR/hugo/$HUGO_VERSION
HUGO_MARKER=$HUGO_DIR/.verified-sha256

hugo_verified() {
  [ -f "$HUGO_MARKER" ] || return 1
  [ "$(cat -- "$HUGO_MARKER")" = "$HUGO_SHA" ] || return 1
  hugo_reports_version "$HUGO_DIR/hugo" "$HUGO_VERSION"
}

fetch_hugo() {
  name=hugo_extended_${HUGO_VERSION}_${PLAT}.tar.gz
  url=$HUGO_DOWNLOAD_BASE/v$HUGO_VERSION/$name
  mkdir -p -- "$TOOLS_DIR" || fail "无法创建 $TOOLS_DIR"
  STAGE=$(mktemp -d "$TOOLS_DIR/tmp.XXXXXXXXXX") || fail "无法在 $TOOLS_DIR 下创建临时目录"

  say "下载 $url"
  # 超时：--retry 救不了停滞的连接；600 秒足够在慢速链路上下完约 20 MB。
  curl -fsSL --retry 3 --connect-timeout 20 --max-time 600 -o "$STAGE/$name" --url "$url" ||
    fail "下载失败：$url"

  actual=$(sha256_of "$STAGE/$name") || fail "无法计算 $name 的 sha256"
  [ "$actual" = "$HUGO_SHA" ] ||
    fail "sha256 不符，拒绝使用 $name：期望 $HUGO_SHA，实际 $actual"

  mkdir -- "$STAGE/dist" || fail "无法创建临时目录"
  tar -xzf "$STAGE/$name" -C "$STAGE/dist" hugo || fail "解压失败：$name 里没有 hugo"
  [ -f "$STAGE/dist/hugo" ] || fail "解压后找不到 hugo"
  chmod 755 "$STAGE/dist/hugo" || fail "无法设置 hugo 的执行权限"
  hugo_reports_version "$STAGE/dist/hugo" "$HUGO_VERSION" || fail "解压出的 hugo 报告的版本不是 v$HUGO_VERSION"
  printf '%s\n' "$HUGO_SHA" > "$STAGE/dist/.verified-sha256" || fail "无法写入校验标记"

  mkdir -p -- "$TOOLS_DIR/hugo" || fail "无法创建 $TOOLS_DIR/hugo"
  if [ -e "$HUGO_DIR" ] || [ -L "$HUGO_DIR" ]; then
    mv -- "$HUGO_DIR" "$STAGE/old" || fail "无法移走旧的 $HUGO_DIR"
  fi
  mv -- "$STAGE/dist" "$HUGO_DIR" || fail "无法落位 $HUGO_DIR"
  rm -rf -- "$STAGE"
  STAGE=
  say "Hugo $HUGO_VERSION 已校验并落位到 $HUGO_DIR"
}

if hugo_verified; then
  say "Hugo $HUGO_VERSION 标记相符，跳过下载"
else
  fetch_hugo
fi

# ---- 3. Python 工具环境 ---------------------------------------------------------
PY_DIR=$TOOLS_DIR/py
PY=$PY_DIR/bin/python
PY_MARKER=$PY_DIR/.verified-requirements-sha256
REQ_SHA=$(sha256_of "$REQUIREMENTS_FILE") || fail "无法计算 requirements.txt 的 sha256"

pagefind_version_ok() { pagefind_reports_version "$PY" "$PAGEFIND_VERSION"; }

py_verified() {
  [ -f "$PY_MARKER" ] || return 1
  [ "$(cat -- "$PY_MARKER")" = "$REQ_SHA" ] || return 1
  pagefind_version_ok
}

build_py() {
  rm -rf -- "$PY_DIR" || fail "无法删除旧的 $PY_DIR"
  mkdir -p -- "$TOOLS_DIR" || fail "无法创建 $TOOLS_DIR"
  python3 -m venv "$PY_DIR" || fail "python3 -m venv 失败（Debian/Ubuntu 需要 python3-venv）"
  "$PY" -m pip install --disable-pip-version-check --require-hashes --only-binary :all: --no-deps \
    -r "$REQUIREMENTS_FILE" || fail "pip 安装失败（哈希不符或下载失败）"
  pagefind_version_ok || fail "安装后 $PY -m pagefind --version 不含 $PAGEFIND_VERSION"
  printf '%s\n' "$REQ_SHA" > "$PY_MARKER" || fail "无法写入 $PY_MARKER"
  say "Python 工具环境已建立：$PY_DIR"
}

if py_verified; then
  say "Python 工具环境标记相符，跳过重建"
else
  build_py
fi
