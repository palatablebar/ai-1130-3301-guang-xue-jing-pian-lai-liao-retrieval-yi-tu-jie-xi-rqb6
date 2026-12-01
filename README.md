> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 光学镜片来料检索意图解析

来料质检员用它处理镜片找料短句，取得带原文定位的采购检索约束。光学件先识别镀膜、直径和公差，再处理否定词、别名冲突及缺参，生成检索约束。

## 启动与演示

```bash
docker compose up -d --build --wait
docker compose exec -T app python -m fixture_query.cli clarify-lens --summary
docker compose exec -T app python -m fixture_query.cli clarify-lens --case exception --summary
docker compose exec -T app python -m fixture_query.cli allocate-orders --case urgent --summary
docker compose exec -T app python -m fixture_query.cli inspect prototype_text
docker compose exec -T app pytest -q
```

- 接口文档 `http://127.0.0.1:18260/docs`


调用 `/api/scenarios/regular`、`/api/scenarios/exception` 或 `/api/scenarios/urgent` 取业务单据，将其中的 `values` 原样 POST 到 `/api/run`。单独执行阶段时，可在接口文档里查看阶段契约。

急单库存分配：`/api/scenarios/urgent` 的 `values` 含多批急单（`batches`）和现货（`stock`）。每张急单沿用检索入口得到直径与镀膜约束，`/api/run` 给出每张单占用了哪批货、哪张单仍在等货。把上一轮回填的 `result.ledger` 原样放回 `ledger` 再提交，可重试同批急单而不重复占库。

CLI 的 `--input` 支持 JSON 文件与标准输入 `-`。`--stop-at` 可以在任一阶段停算。可将完整输出保存到文件，再执行 `verify <决策单路径> --input <原单据路径>` 核对。

[业务规格](docs/SPEC.md)
