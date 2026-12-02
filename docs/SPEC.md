# 海滨风筝放飞日程接口与数据说明

海岸活动编辑查询海岸风筝放飞活动卡时，使用 `POST /api/find-flyouts`。可以在调用之前查看 `GET /healthz` 和 `GET /routes`。

## 查询契约

```json
{
  "at": 1796176800,
  "request": "replay-normal",
  "query": "查 沙地升空",
  "facts": {
    "max_gust_kmh": 27.0,
    "max_cross_kmh": 10.0,
    "min_line_m": 20,
    "kids": true,
    "forecast_ttl": 1800,
    "per_beach": 1
  },
  "limit": 6
}
```

`request` 是同一身份下的幂等键。`at` 使用 UTC Unix 秒，省略时取当前时间。`limit` 范围为 1 至 20。已验证身份可通过 `follows` 指向自己的上一条请求，查询词「还有呢」会沿用原问题，并读取当前词典、目录与授权。相同请求键不能用于不同的输入。批量查询发送到 `POST /api/find-flyouts/batch`，请求体为 `{"queries":[...]}`，最多 24 条，整批使用同一个发布版号。

| 请求字段 | JSON 类型 | 示例 |
|---|---|---|
| `max_gust_kmh` | 数值 | `27.0` |
| `max_cross_kmh` | 数值 | `10.0` |
| `min_line_m` | 整数 | `20` |
| `kids` | 布尔 | `true` |
| `forecast_ttl` | 整数 | `1800` |
| `per_beach` | 整数 | `1` |

查询也接受 ` 阵风上限=值`，可直接提供 `max_gust_kmh`。同一字段在两处给值时必须一致。

## 写入和发布

| 路由 | 关键字段 | 处理 |
|---|---|---|
| `POST /api/import` | `batch`, `rows` | 暂存待发布记录，返回通过数与隔离行。 |
| `POST /api/publish` | `expected`, `batch` 或 `aliases` | 对发布头做版本比较，生成新快照。 |
| `POST /api/rollback` | `expected`, `target` | 保留持续撤回标记与缩小后的授权范围。 |
| `POST /api/signals` | `event`, `target`, `kind`, `revision`, `at`, `data` | 按目标修订号写入实时事件，重试使用原事件键。 |
| `GET /api/state` | 操作员身份 | 查看版本历史和近期响应汇总。 |

发布响应的 `impact` 下用 `beach_bulletins` 展示本版业务目录。运行状态的 `traffic.flight_program` 汇总近期查询中实际出具的结果和拒绝原因。

来源行具有 `key`、`revision`、`label`、`body`、`market`、`group`、`opens`、`closes`、`audience`、`tags` 和领域专用的 `fields`。词典条目包括 `term`、`target`、`locale`、`from`、`until` 与 `priority`。增量撤单只提交 `key`、`revision` 和 `withdraw: true`。时间窗口采用左闭右开。

## 检索与响应

本服务使用 `稀有词匹配与查询覆盖` 文本检索和 `prefix` 辅助路径。每路先确定名次，再加总 `1 / (28 + rank)`。无权限和已停用记录不进入倒排集合。授权变动以当前时间和请求时间中较晚的时间核验，特征观测仍读取请求时点。每个返回结果附业务判定理由、来源和对象修订号。`metrics.considered` 等于 `eligible + withheld`，`rendered` 受结果数量上限约束。

`status=insufficient_evidence` 表示没有可返回的业务结果。常见请求错误包括 `OBJECT_REQUIRED`、`REQUEST_ID_CONFLICT`、`EDITION_ADVANCED`。写请求和读取发布状态要求配置的操作员令牌，匿名查询只能使用读者权限，不能承接其他查询的会话上下文。

## 放飞实绩与首屏排位

`exposure`（曝光）与 `outcome`（放飞结果）事件按目标修订号写入，回执通过 `flight_program.feedback_evidence` 出具每个上榜场次可核对的实绩依据，业务裁决在风窗分之上叠加有界的实绩加成（`flight_record_bonus`，取值 0 至 1）。

- 成功率只以**已收到放飞结果**的曝光为分母：成功计 `successful_flights`，失败计 `failed_flights`；已曝光但尚无结果的场次计入 `pending_feedback`，既不算失败也不获得加成。
- 同一 `receipt` 的重复上报按最后一条去重，不重复计数。
- 实绩只读取与当前记录修订号一致、且 `observed_at` 不晚于查询时刻的事件。场次改版（修订号前进）后，旧版曝光与放飞结果全部失效、实绩归零；晚于查询时刻的反馈不改变当时推荐，补录的结果在下一次查询出具的新回执中参与排位。
- 加成有界且置信度随已裁决样本数增长，因此没有实绩的新场次不会被惩罚，只在名额竞争时让位于有成功放飞记录的老场次。
