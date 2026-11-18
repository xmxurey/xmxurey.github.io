# 每日精选夹具

所有内容均为虚构，不含任何真实的私人字段或私人措辞。

## 用法

每个用例目录下都是一棵 `content/` 子树，叠加到站点副本的根目录（先 `copy_site`，不要写工作树）。
- `valid/content/` 的四个文件合起来应通过全部检查：
  - `daily/digest/2026-11-18.md`：含「出口管制」，供搜索冒烟；
  - `daily/points/2026-11-06.md`：points 类；
  - `daily/digest/2026-11-17.md`：有一个块恰好 600 个码点；
  - `daily/points/2026-11-05.md`：有一段摘要以 `#AI` 开头（不是标题）。
- `invalid/<用例>/content/` 每个只含一个文件，叠加到干净副本后只应违反下表的规则。除 `PATH_PATTERN` 外目标都是 `content/daily/digest/2026-11-18.md`。

块长度口径见设计稿附录 A.3：标题行之间的行用 `\n` 拼起来，`strip()` 后数码点；600 与 601 用例按此精确计数。

## 用例对照表

| 用例目录 | 预期规则 ID | 备注 |
|---|---|---|
| `ENCODING` | `ENCODING` | 正文里有非法 UTF-8 字节 |
| `FM_FORMAT` | `FM_FORMAT` | YAML front matter |
| `FM_DUPLICATE_KEY` | `FM_DUPLICATE_KEY` | `title` 与 `Title` 并存 |
| `FM_FORBIDDEN_KEY__relevant_to_me` | `FM_FORBIDDEN_KEY:relevant_to_me` | 键名本身就是 `field-relevant` 的 pattern，同时还会命中 `TEXT:field-relevant`（无法避免） |
| `FM_FORBIDDEN_KEY__why_relevant` | `FM_FORBIDDEN_KEY:why_relevant` | 同上，同时命中 `TEXT:field-why` |
| `FM_UNKNOWN_KEY__build` | `FM_UNKNOWN_KEY:build` |  |
| `FM_UNKNOWN_KEY__layout` | `FM_UNKNOWN_KEY:layout` |  |
| `FM_MISSING__title` | `FM_MISSING:title` |  |
| `FM_TYPE__tags` | `FM_TYPE:tags` | `tags` 是字符串 |
| `CONTRACT_VERSION` | `CONTRACT_VERSION` | `contract` 为 2 |
| `PATH_PATTERN` | `PATH_PATTERN` | 文件名是 `2026-11-18-2.md`（自带目标路径） |
| `DATE_MISMATCH` | `DATE_MISMATCH` | `date` 为 2026-11-17，文件名为 2026-11-18 |
| `BODY_EMPTY` | `BODY_EMPTY` | front matter 之后没有正文 |
| `ITEM_NO_LINK` | `ITEM_NO_LINK` | `###` 标题没有链接 |
| `HEADING_LEVEL_h4` | `HEADING_LEVEL` | 出现 `####` 标题 |
| `HEADING_LEVEL_rule` | `HEADING_LEVEL` | 出现单独一行 `---` |
| `BODY_CODE_FENCE` | `BODY_CODE_FENCE` | 出现围栏代码行 |
| `ITEM_TOO_LONG` | `ITEM_TOO_LONG` | 一个块恰好 601 个码点 |
| `TEXT__self-relevant` | `TEXT:self-relevant` |  |
| `TEXT__involves` | `TEXT:involves` | pattern `〔涉及` 含 `〔`，同时命中 `TEXT:bracket-open`（无法避免） |
| `TEXT__must-read` | `TEXT:must-read` |  |
| `TEXT__fetch-error` | `TEXT:fetch-error` |  |
| `TEXT__field-relevant` | `TEXT:field-relevant` |  |
| `TEXT__field-why` | `TEXT:field-why` |  |
| `TEXT__bracket-open` | `TEXT:bracket-open` |  |
| `TEXT__bracket-close` | `TEXT:bracket-close` |  |
| `TEXT__todo-dash` | `TEXT:todo-dash` |  |
| `TEXT__done-dash` | `TEXT:done-dash` |  |
| `TEXT__done-dash-upper` | `TEXT:done-dash-upper` |  |
| `TEXT__todo-star` | `TEXT:todo-star` |  |
| `TEXT__shortcode` | `TEXT:shortcode` |  |
| `TEXT__shortcode-md` | `TEXT:shortcode-md` |  |
| `TEXT__image` | `TEXT:image` |  |
| `TEXT__skip-hint` | `TEXT:skip-hint` |  |
| `TEXT__reader-focus` | `TEXT:reader-focus` |  |
| `TEXT__i-hold` | `TEXT:i-hold` |  |
| `TEXT__my-card` | `TEXT:my-card` |  |
