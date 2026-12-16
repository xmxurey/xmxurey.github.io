# 墨问黑白

用 [Hugo](https://gohugo.io/) 搭的个人博客（主题 PaperMod，已 vendor 在 `themes/PaperMod/`），发布到 GitHub Pages。
站内文章分「AI」「里程点数」「随想」三个栏目，写法见下文「写文章」。
另有「每日精选」机制：由另一个仓库的导出脚本生成 `content/daily/` 下的文章，内容格式见 [`docs/daily-contract.md`](docs/daily-contract.md)；目前没有内容，也不在菜单里。

**仓库是公开的。** 私人内容一旦提交并推送就已经公开，构建失败也来不及，所以有三层隐私检查，见下文「隐私检查」。

## 前提条件

- Linux，x86_64 或 arm64（其他平台上本地工具以退出码 2 退出）；
- Python 3.11 及以上（用到 `tomllib`），命令是 `python3`；
- curl（`make tools` 下载 Hugo 和 Python 工具用，需要联网）；
- Node 18 及以上：只有测试要用（搜索冒烟）。

Hugo 和 Pagefind 不用自己装：`make tools` 按 `tools/versions.env` 与 `tools/requirements.txt` 把固定版本和校验和装进 `.tools/`。
注意：当前固定版本的 `hugo version` 输出不含 `+extended`，不要据此判断版本类型；以 `tools/versions.env` 的固定值和 `make tools` 的校验为准。

## 项目命令

所有命令都在仓库根目录运行。

| 命令 | 作用 |
|---|---|
| `make tools` | 下载并校验固定版本的 Hugo、安装 Pagefind 等 Python 工具到 `$TOOLS_DIR`（默认 `.tools`）；需要联网 |
| `make new SECTION=<栏目> SLUG=<文件名>` | 新建一篇文章草稿，见「写文章」 |
| `make check` | L1 源文件隐私检查（`python3 scripts/check_site.py source`），不需要 `.tools` |
| `make build` | 完整构建：L1 → Hugo（带 L2）→ L3 产物扫描 → Pagefind，全部通过才替换 `public/`；任何一步失败都清掉 `public.next/`，保留上一次成功的 `public/` |
| `make test` | 运行全部离线测试 |
| `make verify-pins` | 联网核对 `.github/workflows/` 里每个 action 的 SHA 与注释里的版本一致 |
| `make serve` | `hugo server -D`，写作时用；模板闸门照样生效；没有搜索索引 |
| `make preview` | `make build` 后在 <http://localhost:1313> 预览完整站点，包括搜索 |
| `make clean` | 删除 `public/`、`public.next/` 和 `resources/_gen/` |

只跑一个测试模块：`.tools/py/bin/python -m unittest -v tests.<模块名>`。

### 不进 `make test` 的联网与历史核对

下面这些模块文件名不以 `test_` 开头，所以 `make test` 不会收集。升级依赖或 action 时要手动跑。

| 模块 | 运行方式 | 核对什么 |
|---|---|---|
| `tests/online_action_pins.py` | `make verify-pins` | 工作流里每个 `uses:` 的 SHA 与注释版本一致（联网） |
| `tests/online_requirements.py` | `python3 -m tests.online_requirements` | `requirements.txt` 的哈希在每个支持的平台上都能下载（联网 PyPI） |
| `tests/online_t02_tools.py` | `.tools/py/bin/python -m unittest -v tests.online_t02_tools` | 工具获取脚本的联网验证 |
| `tests/online_t05_tarball.py` | `python3 -m tests.online_t05_tarball` | `themes/PaperMod/` 与固定的上游 tarball 一致（联网） |
| `tests/snapshot_acceptance.py` | `.tools/py/bin/python -m unittest -v tests.snapshot_acceptance` | 本次迁移验收时的数据快照（恰好两篇博客、还没有每日精选、恰好 19 条文本规则、`baseURL` 等于设计值、首页简介是占位文字）；内容或域名变了以后预期会失败，所以不进 `make test` |
| `tests/history_t04_migration.py` | `.tools/py/bin/python -m tests.history_t04_migration` | 迁移的文章与 git 历史里的 Hexo 原文一致（需要历史提交 `ee09163`） |

永久测试都能离线运行，也不依赖 git 历史；依赖历史的核对只放在上面这个手动模块里。

### 搜索冒烟脚本

`tests/search_smoke.mjs`（Node 18+，由 `tests/test_search.py` 调用）用法：

```
node tests/search_smoke.mjs <站点 URL> <查询 JSON 文件> <输出 JSON 文件>
```

- 查询文件是 JSON 字符串数组，如 `["出口管制", "示例"]`；
- 输出是 `{查询: {n, urls, top}}`：`n` 是命中数，`urls` 是命中页面，`top` 最多 3 条，每条不超过 90 个字符的摘要。

## 写文章

文章按栏目放在 `content/posts/` 下，目录就是栏目，网址是 `/posts/<栏目>/<文件名>/`：

| 目录 | 栏目 | 写什么 |
|---|---|---|
| `content/posts/ai/` | AI | AI 工具、用法和观察 |
| `content/posts/points/` | 里程点数 | 信用卡、酒店、机票的玩法，以及好文章的转载解读 |
| `content/posts/notes/` | 随想 | 个人思考、读书笔记 |

新建一篇：`make new SECTION=points SLUG=hotel-winter-promo`。生成的文件是草稿（`draft: true`），日期是当天；写完把 `draft` 改成 `false` 再提交。草稿不会出现在网站上，但文件在公开仓库里，推送后任何人都能看到。

文件名只用小写英文字母、数字、连字符和下划线，以字母或数字开头，不能叫 `index` 或 `page`。每篇文章只属于一个栏目，跨栏目的主题用 `tags`。

### 转载解读

基于别人的文章写的，在 front matter 里填 `sources`，文章顶部会显示「原文」框：

```yaml
sources:
  - name: "站名"
    title: "原文标题"
    url: "https://example.com/original-article"
```

每一项的 `name`、`title`、`url` 都必填，`url` 以 `http://` 或 `https://` 开头；写错时构建失败。

写法：

- 写摘要和自己的解读：对中文读者意味着什么、怎么操作、有什么坑；
- 不整段翻译原文；
- 不搬运原文的图片；
- 凡是基于别人的文章写的，都填 `sources`。

### 加栏目和改首页简介

加一个栏目要改三处，测试会核对它们一致：`content/posts/<栏目>/_index.md`（栏目名和一句简介）、`hugo.toml` 的 `[[menus.main]]`、`pagefind.yml` 的 `glob`。

首页简介在 `hugo.toml` 的 `homeInfoParams.Content`。

## 隐私检查

三层检查共用 `data/publish_rules.toml` 这一份规则：

- L1：`scripts/check_site.py source`，检查 `content/`（`make check`，`make build` 的第一步）；
- L2：Hugo 模板闸门（`layouts/_partials/privacy_gate.html`），构建时读规则文件用 `hugo.Data.publish_rules`（`.Site.Data` 已弃用）；
- L3：`scripts/check_site.py output --dir public.next`，扫描构建产物里除二进制文件以外的每一个文件，不看扩展名（`static/` 下的 `.md`、`.js`、`.svg`、无扩展名文件都会扫）。判据：文件前 8 KB 里有 NUL 字节就算二进制并跳过（图片、字体、压缩包都有），其余一律按 UTF-8 解码（解不了的字节替换掉）后套 `all` 范围的规则。只跳过产物顶层的 `pagefind/`：L3 在 Pagefind 之前运行，而 Hugo 产物里已经有 `pagefind/` 时 `make build` 直接失败，所以这个目录在 L3 运行时还不存在。

检查器只输出 `相对路径:行号: 规则ID`，不打印命中的原文和字段值。规则 ID 的含义见 [`docs/daily-contract.md`](docs/daily-contract.md)。

## 上线步骤

旧站从 `master` 分支发布，`master` 上的 `CNAME` 仍指向一个已经不属于本站的域名；新站从本分支经 GitHub Actions 发布，产物里不放 `CNAME`。下面的顺序不能换。

1. 推送 CNAME 临时修复：在 `master` 上删除 `CNAME`（或改成本站可用的域名），推送。这样回滚到 `master` 时访客不会被 301 到别人的网站。
2. 把 Pages 来源改为 GitHub Actions、清掉自定义域名：仓库 Settings → Pages，Source 选 GitHub Actions，Custom domain 留空。
3. 合并或推送源码分支（当前是 `hexo`，工作流的 `push.branches` 里写的就是它）。工作流只在仓库默认分支上上传和部署（`github.ref` 必须等于默认分支），在其他分支上手动触发只构建和测试；源码分支改名时，改 `push.branches` 这一行，并在 Settings → General 里把新分支设为默认分支。
4. 首次推送后看一次 Actions 运行结果：工作流还没在真实 runner 上跑过。

回滚：内容问题用 `git revert` 后推送。新站整体有问题时，把 Pages 来源切回 `master`，前提是第 1 步已经完成。

## 上线前待办

- [ ] 仓库 Settings → Pages 的来源改为 GitHub Actions。
- [ ] 确认没有残留的自定义域名（Settings → Pages 的 Custom domain 为空）。
- [ ] 确认仓库默认分支是 `hexo`（Settings → General）：工作流只在默认分支上部署。
- [ ] 为 `github-pages` 环境设置只允许 `hexo` 分支部署（Settings → Environments → github-pages → Deployment branches）。
- [ ] 首次推送后看一次 Actions 运行结果。

## 泄露处置

私人内容被提交或推送后：

1. 立刻删除文件，重新构建并部署，让线上页面消失；
2. git 历史里的内容只有改写历史才能去掉，而改写历史（rebase、强制推送）要仓库所有者事先同意；
3. 视内容敏感程度决定是否需要改写历史，并清理已被缓存或复制的位置；
4. 修正导出脚本，让它在 `git commit` 之前运行检查器（见 `docs/daily-contract.md` 第 6 节）。

## 换域名

域名只写在 `hugo.toml` 的 `baseURL` 一处。产物和 `static/` 里不放 `CNAME` 或其他域名文件。换域名的步骤：

1. 改 `hugo.toml` 的 `baseURL`；
2. 运行 `make build` 和 `make test`（测试从 `hugo.toml` 读域名，不用改测试）；
3. 在 Settings → Pages 里配置新域名。

## 升级 Hugo

Hugo 和 Pagefind 的版本和校验和只写在 `tools/versions.env` 与 `tools/requirements.txt` 里，别处不写版本号字面值。

1. 改 `tools/versions.env`（版本与 amd64、arm64 两个校验和）；
2. 运行 `make tools`，再 `make build`、`make test`；
3. 升级 Pagefind 时改 `tools/requirements.txt`，并跑 `python3 -m tests.online_requirements`；
4. 升级 action 时，用 `git ls-remote https://github.com/<owner>/<repo> refs/tags/<tag> 'refs/tags/<tag>^{}'` 取 commit SHA，写成 `owner/repo@<40 位 SHA> # vX.Y.Z`，然后跑 `make verify-pins`；
5. PaperMod 在新版本下出错时，先在项目自己的 `layouts/` 里覆盖修正；`themes/PaperMod/` 一字不改。
