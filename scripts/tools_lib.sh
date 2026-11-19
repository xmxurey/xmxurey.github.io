# 工具标记校验的共用部分：fetch_tools.sh 和 build.sh 都用 `.` 读入本文件。
# 只定义函数，不执行任何命令。调用方必须先定义 fail MSG（打印并以非 0 退出）。
#
# 两个脚本对同一份标记的判断必须一致，所以这些逻辑只在这里写一遍。

# tools_platform：按 uname 设置 TOOLS_PLAT（linux-amd64 / linux-arm64）和
# TOOLS_SHA_KEY（versions.env 里对应平台的 sha256 键名）。平台不支持时返回 1。
tools_platform() {
  case "$(uname -s 2>/dev/null)/$(uname -m 2>/dev/null)" in
    Linux/x86_64 | Linux/amd64) TOOLS_PLAT=linux-amd64 TOOLS_SHA_KEY=HUGO_SHA256_LINUX_AMD64 ;;
    Linux/aarch64 | Linux/arm64) TOOLS_PLAT=linux-arm64 TOOLS_SHA_KEY=HUGO_SHA256_LINUX_ARM64 ;;
    *) return 1 ;;
  esac
}

# env_value FILE KEY：按文本取 FILE 里最后一个 KEY= 的值（不 source，不执行其中内容）。
# 取不到时输出空串，由 read_versions 判为无效。
env_value() { sed -n "s/^$2=//p" "$1" | tail -n 1; }

# read_versions FILE SHA_KEY：设置 HUGO_VERSION、HUGO_SHA（SHA_KEY 的值）和
# PAGEFIND_VERSION；任何一个缺失或格式不对就 fail。
read_versions() {
  HUGO_VERSION=$(env_value "$1" HUGO_VERSION)
  HUGO_SHA=$(env_value "$1" "$2")
  PAGEFIND_VERSION=$(env_value "$1" PAGEFIND_VERSION)
  case "$HUGO_VERSION" in '' | *[!0-9.]*) fail "$1 里的 HUGO_VERSION 无效：'$HUGO_VERSION'" ;; esac
  case "$PAGEFIND_VERSION" in '' | *[!0-9.]*) fail "$1 里的 PAGEFIND_VERSION 无效：'$PAGEFIND_VERSION'" ;; esac
  is_sha256 "$HUGO_SHA" || fail "$1 里的 $2 不是 64 位小写十六进制 sha256"
}

# is_sha256 S：S 恰好是 64 位小写十六进制时返回 0。
is_sha256() {
  case "$1" in '' | *[!0-9a-f]*) return 1 ;; esac
  [ "${#1}" -eq 64 ]
}

# sha256_of FILE：输出 FILE 的 sha256（64 位小写十六进制）。sha256sum 失败或输出
# 不像 sha256 时返回 1，不输出任何东西。不用管道：管道的退出码是最后一个命令的，
# 会吞掉 sha256sum 的失败，让空串被当成哈希。
sha256_of() {
  _sha_out=$(sha256sum < "$1") || return 1
  _sha=${_sha_out%% *}
  is_sha256 "$_sha" || return 1
  printf '%s\n' "$_sha"
}

# version_in TEXT VERSION：TEXT 里有一个完整的 VERSION 时返回 0。前面不能紧跟数字或点，
# 后面不能紧跟数字或点，所以 0.170.1 不匹配 0.170.10、10.170.1 或 0.170.1.2。
version_in() {
  case "$1" in
    "$2" | "$2"[!0-9.]* | *[!0-9.]"$2" | *[!0-9.]"$2"[!0-9.]*) return 0 ;;
  esac
  return 1
}

# hugo_reports_version BIN VERSION：BIN version 的输出里有 vVERSION。
hugo_reports_version() {
  _out=$("$1" version 2>/dev/null) || return 1
  version_in "$_out" "v$2"
}

# pagefind_reports_version PY VERSION：PY -m pagefind --version 的输出里有 VERSION。
pagefind_reports_version() {
  _out=$("$1" -m pagefind --version 2>&1) || return 1
  version_in "$_out" "$2"
}
