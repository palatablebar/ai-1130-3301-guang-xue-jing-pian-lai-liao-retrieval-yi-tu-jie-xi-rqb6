# 光学镜片来料检索意图解析 · 业务规格

来料质检员提交镜片找料短句。光学件先识别镀膜、直径和公差，再处理否定词、别名冲突及缺参，生成检索约束。

最终输出为带原文定位的采购检索约束。决策状态以 `result.decision` 为准，`stages` 按计算顺序保留输入与结果摘要。采购交来的急单沿用同一检索入口取约束，再由库存分配给出可下单的现货批次。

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

### `stock_allocation`

急单库存分配：每张急单先经上面五个阶段得到直径与镀膜约束，再在现货批次中取可下单的货。直径和镀膜条件都满足的批次才可分配。

输入字段 `batches`（obj 数组）、`stock`（rows）、`aliases`（obj）、`allowed_diameters`（json）、`minimum_tolerance`（num）、`maximum_tolerance`（num），可选 `ledger`（obj 数组，上一轮回填的台账）。

- 同一张单据里的多批急单共用同一份现货，累计占用不得超过批次数量；不足数量时整单转为等货（`WAITING`），不做拆半签发。
- 只能用少数批次的急单先分，有替代货的急单后分；挑货时先取其他急单也能用到的批次，把紧缺件尽量留给只能用它的人。找不到替代货的急单因此仍在等货，而有替代货的急单早已改拿别的现货。
- 每张急单的结果写明 `status`（`ISSUED`/`WAITING`/`NEEDS_CLARIFICATION`）、占用的 `allocations`（批次、镀膜、直径与数量）、`reason` 与 `shortfall`；`stock` 汇总每批的已占与剩余。
- 回填 `ledger` 时，同批急单原样回放、不再二次占库；其余台账条目从现货中预先扣除，保证后交的急单不能拿到已被占用的货。同一编号的急单不能同时作为新急单和台账条目重复提交。

可复算核对项 `decision`、`batches.0.orders.0.status`、`stock.0.remaining`。

## 单据与核对

`rows` 是由对象组成的数组，`obj` 是键值对象，`words` 是字符串数组，`ints` 是整数数组。数值须有限。快照中的后续字段由前序模块派生。

单据时点使用业务输入约定的分钟或日序，具体单位见阶段规则。运行指纹以按键排序的 UTF-8 JSON 计算 SHA-256。相同单据与策略重跑生成同一指纹。

下游动作由 `result.handoff` 记录。检索单据的 `handoff` 给出采购清单或补问；库存分配单据的 `result` 直接给出每张急单的占用与等货状态，并以同一收据格式封印。业务状态与请求错误分别处理。字段缺失或无效返回 422。有效单据依据模块输出给出签发、冻结、转派或保留证据的结论。
