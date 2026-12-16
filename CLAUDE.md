# CLAUDE.md（给在这个仓库里工作的 AI 代理）

这是公开仓库，Hugo 站点，发布到 GitHub Pages。用户文档见 `README.md`，每日精选内容契约见 `docs/daily-contract.md`。

## 铁律

1. **不绕过、不放宽隐私检查。** `scripts/check_site.py`（L1/L3）和模板闸门 `privacy_gate`（L2）三层共用 `data/publish_rules.toml`，那是规则的唯一来源。要改规则只能改这个文件，而且要用户同意。不要在脚本或模板里另写一份规则。
2. **任何日志或输出都不能打印命中的私人文本。** 检查器只输出路径、行号、规则 ID 和键名；未预期的异常只打印类型名。
3. **不改 `themes/` 里的文件。** `themes/PaperMod/` 一字不改；覆盖放在项目自己的 `layouts/`、`i18n/`、`content/` 下。
4. **版本号只改 `tools/versions.env` 和 `tools/requirements.txt`。** 别处（Makefile、工作流、文档）不写版本号字面值。action 的 SHA 只能用 `git ls-remote` 取，改完要跑 `make verify-pins`。
5. **Python 工具只用 `$PY -m <模块>` 调用**，不调用 `.tools/py/bin/` 下的控制台脚本。测试模块写 `from tests import support`，不写 `import support`；所有命令在仓库根目录运行。
6. **加 `cascade` 时**，必须同时把下发的键登记到 `data/publish_rules.toml` 的 `site_cascade_keys`。
7. **博客图片放站内**（`static/` 或页面 bundle），不引用外部图片、脚本、样式、字体和嵌入。
8. **夹具只用虚构的私人值。** 不要从 `~/daily` 复制任何真实内容；文档示例同理，也不要写入邮箱、所在地或持有的卡。
9. **推送、改仓库设置、改写历史都要用户事先同意。** 每次单独问。

补充约定：

- 测试不写工作树：构建输出到 `tempfile` 目录，要改内容的测试先 `support.copy_site` 再改副本。唯一例外是 `make tools` 写的 `$TOOLS_DIR`。构建也只对副本做。
- 永久测试离线可跑，也不依赖 git 历史；联网或依赖历史的核对放在不以 `test_` 开头的模块里（见 README）。
- 测试需要的工具（Hugo、Pagefind、Node 18+）找不到时测试失败，不跳过。
- Hugo 读规则文件用 `hugo.Data.publish_rules`，不用已弃用的 `.Site.Data`；构建日志里不能出现 `WARN` 或 `deprecated`。
- 产物里不放 `CNAME`；域名只写在 `baseURL` 一处。
- 遇到 PaperMod 在固定的 Hugo 版本下出错：先在 `layouts/` 里覆盖修正，修不了就停下来上报，不要私自换 Hugo 版本。
- 规则只用字面子串，不用正则。

## 写文章

- 文章放在 `content/posts/<栏目>/`，栏目是 `ai`、`points`、`notes`，目录决定栏目；新建用 `make new SECTION=<栏目> SLUG=<文件名>`。加栏目要同时改 `content/posts/<栏目>/_index.md`、`hugo.toml` 的菜单和 `pagefind.yml` 的 `glob`。
- 帮用户起草转载解读时：写摘要和自己的解读（对中文读者意味着什么、怎么操作、有什么坑）；不整段翻译原文；不搬运原文的图片；凡是基于别人的文章写的，都填 front matter 的 `sources`。

## 项目命令（仓库根目录）

- setup：`make tools`（联网）
- 新建文章：`make new SECTION=<栏目> SLUG=<文件名>`
- 构建：`make build`
- 全量测试：`make test`
- 单个测试模块：`.tools/py/bin/python -m unittest -v tests.<模块名>`
- 检查（lint）：`make check`
- 联网核对 action 固定：`make verify-pins`
- 写作预览：`make serve`；完整预览：`make preview`
