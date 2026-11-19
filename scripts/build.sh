#!/bin/sh
# make build：在 public.next/ 里构建并检查，全部通过才替换 public/。
#
#   ① 工具标记与 tools/versions.env、tools/requirements.txt 一致（否则提示 make tools）
#   ② L1：check_site.py source
#   ③ hugo --minify -d public.next（模板闸门 L2 在这里生效）
#   ④ L3：check_site.py output --dir public.next
#   ⑤ Pagefind 为 public.next 建索引
#   ⑥ rm -rf public && mv public.next public
#
# 环境变量：TOOLS_DIR 工具目录，默认 .tools（相对于调用时的当前目录；Makefile 会 export）。
# 退出码：0 成功；2 平台不支持；其他非 0 一律是失败。
#
# 不变量：
#   - 顺序不能换：L3 必须在 Pagefind 之前，索引只能从已经检查过的产物生成。
#   - 任何一步失败（含被信号中断）都删掉 public.next/；上一次成功的 public/ 原样保留，
#     它当时已经通过了全部检查。Hugo 在 L2 报错前就会写出部分产物，所以这一条不能省。
#   - 检查器的违规清单（只有路径、行号、规则 ID）一律送到 stderr。
#   - 工具标记的判断（平台、版本清单、sha256、版本匹配）用 scripts/tools_lib.sh，
#     与 fetch_tools.sh 的跳过条件是同一份代码。
set -u

case "${TOOLS_DIR:-.tools}" in
  /*) TOOLS_DIR=${TOOLS_DIR:-.tools} ;;
  *) TOOLS_DIR=$(pwd)/${TOOLS_DIR:-.tools} ;;
esac
ROOT=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd) || exit 1
# Pagefind 从当前目录读 pagefind.yml，Hugo 默认以当前目录为站点源，所以在仓库根运行。
cd -- "$ROOT" || exit 1

VERSIONS_FILE=tools/versions.env
REQUIREMENTS_FILE=tools/requirements.txt
NEXT=public.next

say() { printf 'build: %s\n' "$*"; }
fail() { printf 'build: %s\n' "$*" >&2; exit 1; }
need_tools() { fail "$*；请先运行 make tools（TOOLS_DIR=$TOOLS_DIR）"; }

. scripts/tools_lib.sh || exit 1

# 从这里起，任何退出都清掉 public.next/（成功时它已经改名为 public/）。装在第 ① 步
# 之前：上一次被 SIGKILL 的构建留下的 public.next/，在标记检查失败时也要清掉。
cleanup() {
  rc=$?
  rm -rf -- "$NEXT"
  [ "$rc" -eq 0 ] || exit "$rc"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

# ---- ① 工具标记 -------------------------------------------------------------
if ! tools_platform; then
  printf 'build: 不支持的平台（本地工具只支持 Linux x86_64 和 arm64）\n' >&2
  exit 2
fi
SHA_KEY=$TOOLS_SHA_KEY

[ -r "$VERSIONS_FILE" ] || fail "读不到 $VERSIONS_FILE"
[ -r "$REQUIREMENTS_FILE" ] || fail "读不到 $REQUIREMENTS_FILE"
read_versions "$VERSIONS_FILE" "$SHA_KEY"

HUGO_DIR=$TOOLS_DIR/hugo/$HUGO_VERSION
HUGO=$HUGO_DIR/hugo
PY=$TOOLS_DIR/py/bin/python

# 标记文件由 fetch_tools.sh 写成 "<sha hex>\n"；与它的跳过条件用同一种比较。
[ -f "$HUGO_DIR/.verified-sha256" ] &&
  [ "$(cat -- "$HUGO_DIR/.verified-sha256")" = "$HUGO_SHA" ] ||
  need_tools "Hugo $HUGO_VERSION 的校验标记缺失或与 $VERSIONS_FILE 不一致"
[ -x "$HUGO" ] || need_tools "找不到 $HUGO"
hugo_reports_version "$HUGO" "$HUGO_VERSION" || need_tools "$HUGO 报告的版本不是 v$HUGO_VERSION"

REQ_SHA=$(sha256_of "$REQUIREMENTS_FILE") || fail "无法计算 $REQUIREMENTS_FILE 的 sha256"
[ -f "$TOOLS_DIR/py/.verified-requirements-sha256" ] &&
  [ "$(cat -- "$TOOLS_DIR/py/.verified-requirements-sha256")" = "$REQ_SHA" ] ||
  need_tools "Python 工具环境的标记缺失或与 $REQUIREMENTS_FILE 不一致"
pagefind_reports_version "$PY" "$PAGEFIND_VERSION" ||
  need_tools "$PY -m pagefind 不可用或版本不是 $PAGEFIND_VERSION"

# ---- ② L1 -------------------------------------------------------------------
say "L1 源文件检查"
python3 scripts/check_site.py source --root "$ROOT" >&2 || fail "L1 源文件检查未通过"

# ---- ③ Hugo（带 L2） ---------------------------------------------------------
rm -rf -- "$NEXT" || fail "无法删除旧的 $NEXT/"
say "Hugo 构建到 $NEXT/"
"$HUGO" --minify -d "$NEXT" || fail "Hugo 构建失败（含模板闸门 L2）"
# L3 不扫顶层 pagefind/（那里是 Pagefind 的索引），Pagefind 也不会清空已有的 pagefind/。
# Hugo 产物里若已经有 pagefind/（如 static/pagefind/），其中的文件会绕过 L3 被发布。
if [ -e "$NEXT/pagefind" ] || [ -L "$NEXT/pagefind" ]; then
  fail "Hugo 产物里不能有 pagefind/（static/、layouts/ 不得产生这个目录；它不经 L3 检查）"
fi

# ---- ④ L3 -------------------------------------------------------------------
say "L3 产物扫描"
python3 scripts/check_site.py output --root "$ROOT" --dir "$NEXT" >&2 || fail "L3 产物扫描未通过"

# ---- ⑤ Pagefind -------------------------------------------------------------
say "Pagefind 建索引"
"$PY" -m pagefind --site "$NEXT" || fail "Pagefind 建索引失败"
[ -f "$NEXT/pagefind/pagefind-entry.json" ] || fail "Pagefind 没有生成 pagefind-entry.json"

# ---- ⑥ 替换 public/ ----------------------------------------------------------
rm -rf -- public || fail "无法删除旧的 public/"
mv -- "$NEXT" public || fail "无法把 $NEXT/ 改名为 public/"
say "完成：public/"
