# 光学镜片来料检索意图解析 · 业务规格

来料质检员提交镜片找料短句。光学件先识别镀膜、直径和公差，再处理否定词、别名冲突及缺参，生成检索约束。

最终输出为带原文定位的采购检索约束。决策状态以 `result.decision` 为准，`stages` 按计算顺序保留输入与结果摘要。

## 决策阶段

### `prototype_text`

保留 Unicode NFKC 和大小写规范化后的原始切片，压缩空白保留其覆盖区间。

输入字段 `query`（str）。

可复算核对项 `normalized`、`offsets.3`。

### `lens_spans`

数字使用显式单位和独立的正负公差表达式，保留数值类型和原文起止点。

输入字段 `normalized`（str）、`offsets`（json）。

可复算核对项 `measures.0.mm`、`measures.1.kind`、`measures.1.mm`。

### `coating_dictionary`

扩展镀膜别名，按原文范围的最长匹配去重，保留歧义和否定作用域。

输入字段 `normalized`（str）、`offsets`（json）、`aliases`（obj）。

可复算核对项 `coatings.0.choices`、`coatings.1.negated`。

### `dimensional_filter`

按 Decimal 核对公差端点与目录标称直径，双解都保留供补问。

输入字段 `measures`（rows）、`allowed_diameters`（json）、`minimum_tolerance`（num）、`maximum_tolerance`（num）。

可复算核对项 `dimensions.status`、`dimensions.eligible`。

### `requisition_intent`

保留可审计的纳入与排除条件，出现冲突、缺参或镀膜歧义时生成补问而非宽搜。

输入字段 `dimensions`（obj）、`coatings`（rows）。

可复算核对项 `decision`、`constraints.include`、`constraints.exclude`。

## 单据与核对

`rows` 是由对象组成的数组，`obj` 是键值对象，`words` 是字符串数组，`ints` 是整数数组。数值须有限。快照中的后续字段由前序模块派生。

单据时点使用业务输入约定的分钟或日序，具体单位见阶段规则。运行指纹以按键排序的 UTF-8 JSON 计算 SHA-256。相同单据与策略重跑生成同一指纹。

下游动作由 `result.handoff` 记录。业务状态与请求错误分别处理。字段缺失或无效返回 422。有效单据依据模块输出给出签发、冻结、转派或保留证据的结论。
