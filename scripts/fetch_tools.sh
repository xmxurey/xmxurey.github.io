#!/bin/sh
# 获取并校验本地工具：Hugo extended 二进制，以及装有 pagefind、PyYAML 的 Python 环境。
#
# 环境变量：
#   TOOLS_DIR           工具目录，默认 .tools（相对于当前目录）。本脚本只写这个目录。
#   HUGO_DOWNLOAD_BASE  Hugo 下载源，默认 GitHub releases；只给测试改成 file:// 假源用。
# 版本与校验和只读 tools/versions.env 和 tools/requirements.txt（相对于本脚本所在仓库）。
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

# ---- 1. 平台（在写任何东西之前判断） ---------------------------------------
os=$(uname -s 2>/dev/null)
machine=$(uname -m 2>/dev/null)
case "$os/$machine" in
  Linux/x86_64 | Linux/amd64) PLAT=linux-amd64 SHA_KEY=HUGO_SHA256_LINUX_AMD64 ;;
  Linux/aarch64 | Linux/arm64) PLAT=linux-arm64 SHA_KEY=HUGO_SHA256_LINUX_ARM64 ;;
  *) unsupported "不支持的平台：$os $machine（本地工具只支持 Linux x86_64 和 arm64）" ;;
esac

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
env_value() { sed -n "s/^$1=//p" "$VERSIONS_FILE" | tail -n 1; }

HUGO_VERSION=$(env_value HUGO_VERSION)
HUGO_SHA=$(env_value "$SHA_KEY")
PAGEFIND_VERSION=$(env_value PAGEFIND_VERSION)
case "$HUGO_VERSION" in '' | *[!0-9.]*) fail "versions.env 里的 HUGO_VERSION 无效：'$HUGO_VERSION'" ;; esac
case "$PAGEFIND_VERSION" in '' | *[!0-9.]*) fail "versions.env 里的 PAGEFIND_VERSION 无效：'$PAGEFIND_VERSION'" ;; esac
case "$HUGO_SHA" in *[!0-9a-f]*) fail "versions.env 里的 $SHA_KEY 不是小写十六进制" ;; esac
[ "${#HUGO_SHA}" -eq 64 ] || fail "versions.env 里的 $SHA_KEY 不是 64 位 sha256"

sha256_of() { sha256sum < "$1" | cut -d ' ' -f 1; }

# ---- 2. Hugo ------------------------------------------------------------------
HUGO_DIR=$TOOLS_DIR/hugo/$HUGO_VERSION
HUGO_MARKER=$HUGO_DIR/.verified-sha256

# $1 是 hugo 可执行文件路径；输出里有 v$HUGO_VERSION 才算版本相符。
hugo_reports_version() {
  out=$("$1" version 2>/dev/null) || return 1
  case "$out" in *"v$HUGO_VERSION"*) return 0 ;; esac
  return 1
}

hugo_verified() {
  [ -f "$HUGO_MARKER" ] || return 1
  [ "$(cat -- "$HUGO_MARKER")" = "$HUGO_SHA" ] || return 1
  hugo_reports_version "$HUGO_DIR/hugo"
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
  hugo_reports_version "$STAGE/dist/hugo" || fail "解压出的 hugo 报告的版本不是 v$HUGO_VERSION"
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

pagefind_version_ok() {
  out=$("$PY" -m pagefind --version 2>&1) || return 1
  case "$out" in *"$PAGEFIND_VERSION"*) return 0 ;; esac
  return 1
}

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
