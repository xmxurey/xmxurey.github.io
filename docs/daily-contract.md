# 每日精选内容契约 v1

本文是「每日精选」栏目的内容接口：另一个仓库里的导出脚本照着它生成文件，本站在构建时按同一份规则检查。
导出脚本是隐私的第一道防线，站点检查是第二道。本文所有示例值都是虚构的。

规则的唯一来源是 `data/publish_rules.toml`；检查器是 `scripts/check_site.py`（只用标准库，系统的 `python3`（3.11+）就能运行）。本文与它们不一致时，以规则文件和检查器为准，并应当修正本文。

## 1. 位置与文件

- 路径 `content/daily/<stream>/YYYY-MM-DD.md`，`<stream>` 取 `digest` 或 `points`。每个 stream 每天一个文件；重新导出就整文件覆盖，写法是「临时文件 → rename」。
- UTF-8，不带 BOM，换行用 LF。不附带图片或其他文件。
- 不写 `_index.md`，也不写 `content/daily/` 以外的任何路径。`content/daily/_index.md` 和 `content/daily/<stream>/_index.md` 归站点所有；`content/daily/` 下其他任何文件（包括别处的 `_index.md`，如 `content/daily/digest/2026-11-18/_index.md`）都按每日精选文章检查，并报 `PATH_PATTERN`。

## 2. front matter

放在文件最开头，是一个 JSON 对象（不是 YAML，也不是 TOML）。示例：

```json
{
  "title": "虚构信息日报 · 2026-11-18",
  "date": "2026-11-18",
  "contract": 1,
  "description": "示例数据，内容均为虚构",
  "tags": ["示例"]
}
```

- 必填：`title`（非空字符串）；`date`（`YYYY-MM-DD`，必须和文件名相同）；`contract`（整数，必须在站点的 `accepted_contracts` 里，目前是 1）。
- 可选：`description`（字符串）；`tags`（字符串列表）；`draft`（布尔）。`draft: true` 只是不发布，内容照样在公开仓库里。
- 白名单以外的键一律拒绝，比较时不分大小写；同一个键只能出现一次（大小写不同也算重复）。白名单按文件声明的 `contract` 版本确定。
- 禁用键（全站、任何页面都不许出现）：`relevant_to_me`、`why_relevant`。

## 3. 正文

示例（紧接在 front matter 之后，中间空一行）：

```markdown
## 虚构要闻

### [虚构的出口管制新规解读](https://example.com/fictional/export-control)

某虚构机构就出口管制范围发布了示例说明，本条仅为演示数据。（截止 2026-11-30）

### [虚构的行业数据周报](https://example.com/fictional/weekly)

示例摘要，仅用于演示。
```

- 每个条目以三级标题开头，标题就是原文链接：`### [原文标题](https://原文网址)`；下面跟一段简短的中文摘要。可选用 `## 分组名` 做分组。
- 标题行的唯一定义：匹配 `^ {0,3}#{1,6}([ \t]|$)` 的行，即 ATX 标题。`#AI` 这样 `#` 后面没有空格的行不是标题，算在块里。
  - `##`：分组标题，不要求带链接。
  - `###`：条目标题，整行必须是 `### [文字](http(s)://…)`，否则报 `ITEM_NO_LINK`。
  - `#`、`####`、`#####`、`######`：报 `HEADING_LEVEL`。
  - 只由 `=` 或 `-` 组成的行（最多 3 个前导空格和任意尾随空白）报 `HEADING_LEVEL`：它会把上一行变成 setext 标题，或者渲染成分隔线。
  - 以三个反引号或 `~~~` 开头的围栏代码行报 `BODY_CODE_FENCE`：禁用围栏能让标题判定没有歧义。
- 块与长度：
  - 块是一个标题行之后、到下一个标题行或文件末尾之间的所有行；第一个标题之前的前言也算一个块。
  - 块长度：把这些行用 `\n` 拼起来，`strip()` 去掉首尾空白，数 Unicode 码点数。Markdown 记号、行内空白和换行都计入。
  - 每块不超过 `item_max_chars`（600），超过报 `ITEM_TOO_LONG`。只发摘要，不转载全文；导出方截断时按同一口径计数。
- 截止日期写在摘要末尾，形如 `（截止 2026-11-30）`。
- `BODY_EMPTY` 指正文里没有任何 `###` 条目（只有 `##` 分组或空正文也算）。
- 不得使用 Hugo shortcode 和 Markdown 图片语法（见第 5 节）。原文里本来就有这几个字符时，导出方改用全角字符或删掉。
- 不要内部条目 ID、待办框、原始 HTML（原始 HTML 不会被渲染，站点只输出 `<!-- raw HTML omitted -->`）。

## 4. 规则 ID 一览

检查器只输出 `相对路径:行号: 规则ID`，最后一行是 `共 N 条违规`；任何时候都不打印命中的原文或字段值。导出脚本的告警同样只写规则 ID，不写原文。

| 规则 ID | 含义 |
|---|---|
| `ENCODING` | 带 BOM，或不是合法的 UTF-8 |
| `FM_FORMAT` | front matter 不是文件开头的 JSON 对象，或 JSON 无法解析 |
| `FM_DUPLICATE_KEY` | 键重复（不分大小写） |
| `FM_FORBIDDEN_KEY:<key>` | 出现禁用键，`<key>` 是该键名（小写） |
| `FM_UNKNOWN_KEY:<key>` | 白名单以外的键；键名不是安全的 ASCII 时不打印原键名，写成 `FM_UNKNOWN_KEY:?` |
| `FM_MISSING:<key>` | 缺必填键 |
| `FM_TYPE:<key>` | 键的值类型不对 |
| `CONTRACT_VERSION` | `contract` 不在 `accepted_contracts` 里 |
| `PATH_PATTERN` | 路径不是 `content/daily/<stream>/YYYY-MM-DD.md`（站点自有的 `_index.md` 除外） |
| `DATE_MISMATCH` | `date` 与文件名中的日期不同 |
| `BODY_EMPTY` | 正文没有任何 `###` 条目 |
| `ITEM_NO_LINK` | `###` 标题不是 `### [文字](http(s)://…)` |
| `HEADING_LEVEL` | 出现 `#`、`####` 及以下标题，或只由 `=`、`-` 组成的行 |
| `BODY_CODE_FENCE` | 出现围栏代码行 |
| `ITEM_TOO_LONG` | 某个块超过 `item_max_chars` |
| `TEXT:<规则 id>` | 命中文本规则，见第 5 节，每条规则一个 ID |

次序与互斥：

- front matter 出现禁用键时，只报 `FM_FORBIDDEN_KEY:<key>`，不再另报同一个键的 `FM_UNKNOWN_KEY`。
- front matter 无法按契约解析（`ENCODING`、`FM_FORMAT`、`FM_DUPLICATE_KEY`）时，不再检查正文。
- 一个文件可以同时命中多条规则；禁用键的键名本身也是文本规则的 pattern，所以会同时报对应的 `TEXT:` 规则。

## 5. 不得出现的内容

文本规则都是字面子串，按行匹配，front matter 里解码后的字符串也会检查。`all` 范围对全站所有内容生效，`daily` 范围只对 daily 文章生效。

| 规则 ID | 范围 | 字面子串 |
|---|---|---|
| `TEXT:self-relevant` | all | `与我相关` |
| `TEXT:involves` | all | `〔涉及` |
| `TEXT:must-read` | all | `今日必读` |
| `TEXT:fetch-error` | all | `抓取异常` |
| `TEXT:field-relevant` | all | `relevant_to_me` |
| `TEXT:field-why` | all | `why_relevant` |
| `TEXT:bracket-open` | daily | `〔` |
| `TEXT:bracket-close` | daily | `〕` |
| `TEXT:todo-dash` | daily | `- [ ]` |
| `TEXT:done-dash` | daily | `- [x]` |
| `TEXT:done-dash-upper` | daily | `- [X]` |
| `TEXT:todo-star` | daily | `* [ ]` |
| `TEXT:shortcode` | daily | `{{<` |
| `TEXT:shortcode-md` | daily | `{{%` |
| `TEXT:image` | daily | `![` |
| `TEXT:skip-hint` | daily | `可略过` |
| `TEXT:reader-focus` | daily | `读者关注` |
| `TEXT:i-hold` | daily | `我持有` |
| `TEXT:my-card` | daily | `我的卡` |

站点检查不出来、只能靠导出脚本的几类：

- 按「与我相关」排序或分组（这本身就暴露了关注点）；
- 「今日必读」被改名后再出现；
- 不在上表里的、写给本人看的措辞；
- 能推断出作者持有哪些卡、住在哪里的任何表述。

## 6. 导出脚本的义务

1. 生成文件后、`git commit` 之前，用系统的 `python3` 运行 `python3 scripts/check_site.py source <本次新增或修改的文件…>`。退出码不是 0 就不提交，并且告警（只写规则 ID）。
2. 退出码：`0` 通过；`1` 有违规；`2` 规则文件缺失或无法解析、参数错误、Python 版本过低，以及任何未预期的异常（只打印 `内部错误: <异常类型名>`）。出错一律按失败处理。
3. 仓库是公开的：构建期检查只能挡住发布，挡不住已经提交并推送的内容。所以第 1 条是硬性要求。

## 7. 契约演进

- 升级到 v2：站点加 `[daily.contracts."2"]`，并把 2 加进 `accepted_contracts`；导出方从此写 `"contract": 2`。
- v1 的旧文件照常按 v1 的白名单通过，不用改写。
- 只有在站点所有者同意之后，才能把某个版本移出 `accepted_contracts`；移出前必须先迁移该版本的所有文件。
- 禁用文本规则不分版本，对全部历史文件生效。收紧以后，旧文件命中就会让构建失败，这是有意为之：命中就意味着已发布的内容含私人措辞，必须修改。
