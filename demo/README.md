# Hermes × OpenCode 协同演示

一句话：用一个仿真 OpenCode 服务，把 **Hermes 侧真代码**（HTTP API 应用程序接口 → Celery 队列 → worker 工作进程 → OpenCode 客户端 → 数据库落库 → 流式回吐）整条协同链跑给人看，并顺带把两条已登记缺陷的**实际后果**摆在同一屏上。

## 边界（先读这段）

| 项 | 本 demo 的实情 |
| --- | --- |
| Hermes 侧 | **真代码**。跑的是仓内 `app/`（compose 复用本机现有镜像，见下） |
| OpenCode 侧 | **仿真**（`demo/mock_opencode.py`，纯标准库，按 `app/opencode.py` 的实测契约实现） |
| 模型侧 | **仿真**。mock 回的文本是固定话术，没有任何真实模型参与 |
| 因此能证 | 调用序列、鉴权、事件流解析、幂等、取消与中断、状态机与终态落库、工作区一致性、diff 取法的对错对照 |
| 因此**不能**证 | 真实模型 turn 质量、真实 OpenCode 1.19.6 可用、非空 diff 真机验收、E1–E8 |

> 本目录的存在不代表「非空 diff 已验收」。台账里那两项仍是 **BLOCKED**，放行条件是一个供应商 Token（访问令牌）＋两处仓内修复点名。

## 快速开始

```bash
bash demo/up.sh            # 起独立栈 hapdemo（端口见下）并生成 demo/.env.demo
# 打开 http://127.0.0.1:18081/  按 1→5 点
bash demo/probe.sh         # 不想开浏览器时，用这条出同样的逐环节读数（写进 demo/logs/<时间戳>/）
bash demo/down.sh          # 停栈；--purge 连数据卷一起删
```

端口全部只绑 127.0.0.1：Hermes API 18811、仿真 OpenCode 18891、Postgres 15444、Redis 6390、演示页 18081。
现役 `hermes-oc` 六容器与旧栈 18800/15433 与本目录无共享资源，起停互不影响（`up.sh` 起栈前逐个端口实测，占用即退出）。

## 镜像来源（可复核）

`docker-compose.demo.yml` 里 api/worker **不重新构建**，直接用本机已有的
`hermes-oc-api:latest` / `hermes-oc-worker:latest`（现役同一批镜像），因此：

- 优点：不起 `docker build`，不动现役容器。
- 代价：镜像内容以它被构建时为准，工作区里未提交的改动不一定在里面。要跑当前工作树代码，需先构建（属另一件事，未做）。

## 页面点法与每步判据

1. **连上演示栈** → `/health` 200；`/__mock/state` 200；填 OpenCode 口令后能看到 Hermes 用的那种 Basic Auth（基础认证）健康检查读数。
2. **建租户** → `POST /v1/admin/tenants` 201，返回体含一次性明文 `api_key`。判据：此后 `GET /v1/admin/tenants` 只回哈希前缀。
3. **注册 Agent** → `POST /v1/agents` 201。判据：此刻 `coding_workspace`/`opencode_base_url` 为空，直接提交编程任务会被 409 挡住——这条也要看一眼，它是「未绑定就不许走 OpenCode」的闸。
4. **绑定运行时** → `PATCH /v1/admin/agents/{id}/coding-runtime`，url 固定 `http://opencode-mock:4096`。判据：`GET` 回 `status=healthy` 且 `workspace_evidence.consistency=consistent`（Hermes 期望目录与 OpenCode 报告目录一致）。
5. **提交任务** → 流式走 `POST /v1/tasks/stream`，右侧事件流应依次出现 `task` → `progress` → 多条 `token` → `result` → `[DONE]`。终态卡片里 `execution_backend` 应为 `opencode`。

## 场景开关（第 6 区）

仿真服务的状态可在线切换，切完直接提交任务即可复现：

| 场景 | Hermes 侧应出现的读数 | 说明 |
| --- | --- | --- |
| `normal` | `succeeded`，`changes` 为空数组 | 默认。空数组就是 A-4 的真实后果 |
| `slow` | `token` 事件逐条拉开 | 看流式增量穿过 worker 落到 `tasks.result.partial_output` |
| `error` | `failed`，错误里带 `session.error` 内容 | OpenCode 侧报错如何变成 Hermes 的失败终态 |
| `n1_hang` | 一直无事件 → 读超时 → 失败 | **复现 N-1**：prompt 受理并给出 `admittedSeq` 但 turn 从不执行 |
| `no_change` | `succeeded`，OpenCode 侧记账 0 项改动 | 反控制：区分「真没改动」与「有改动但取不到」 |

另有两组开关：

- **A-4 严格 / 放开**：`strict_a4=true` 时不带 `messageID` 的 `/session/{id}/diff` 返回 `[]`（真实 1.19.6 的形状）；切成 `false` 后同一请求直接返回非空——这就是修好以后该看到的效果，**不用改一行仓内代码**就能看到差别。
- **`/path` worktree**：`none` 时 `worktree=/`（阶段 A 实测的「镜像内无 git 可执行」形状），`git` 时 `worktree=/workspace`。**切它不会改变面板读数**：`app/opencode.py:245` 把 `server_worktree` 取了回来，但整条读取链（`app/routes/admin.py:243` 只取 `server_directory`）没有任何使用点。这条登记为观察项，不算缺陷。

改动按轮次归属：mock 里每一轮的 diff 记录挂在**该轮的用户消息 id** 上，所以 `no_change` 场景那轮的「正确取法」也是 0 项，不会把上一轮的改动算到它头上。

## 浏览器复验读数（2026-12-18，Qoder 内置浏览器）

| 项 | 读数 |
| --- | --- |
| 第 1 区 三项探活 | Hermes `/health` 200、mock `/__mock/state` 200、**带 Basic Auth 的健康检查 200**（Bearer 一律 401，与真实契约一致） |
| 第 2～4 区 | 建租户 201／领明文 Key、建 Agent（`coding_workspace` 与 `opencode_base_url` 均空）、绑定后 `status healthy`，任务跑完再读 `一致性 consistent`，期望目录与 OpenCode 报告目录同为 `/workspace/agent-a` |
| 第 5 区 流式 | 事件序列 `task(queued) → progress(running,10) → token ×N → result → [DONE]`，终态 `succeeded` |
| 第 5 区 异步 | 受理 202 → 轮询第 1 秒即 `succeeded progress=100`；同 `Idempotency-Key` 重发回到**同一个 task_id** |
| 取消 | 运行中点取消 → mock 侧记账 `POST /api/session/{id}/interrupt 204`，事件流给 `event: error status=cancelled`，终态 `cancelled` |
| 五场景 | `normal` succeeded／`slow` token 拉开／`error` failed 带 `session.error` 原文／`n1_hang` 无事件直至取消或超时／`no_change` succeeded 且三取法全 0 项 |
| A-4 对照 | 严格档 `0 / 1 / 0`；切成放开档第一行变 `1 / 1 / 0` |
| 调用序列 | 单轮任务的 mock 侧记账固定为 `POST /api/session → GET /global/event → POST …/prompt → GET …/message → GET /session/{id}/diff`，diff 那行明细写 `messageID=n`，直接指认 A-4 |
| 控制台 | `list_console_messages` 返回无记录（含跨域报错在内 0 条） |
| 布局 | 781px 视口下 `scrollWidth-clientWidth > 2` 的元素 0 个、越界元素 0 个；顶部证据等级横幅正常渲染 |

> **未做视觉复核**：内置浏览器表面 `visible=false`，`take_screenshot` 报 `NATIVE_BROWSER_VIEWPORT_UNAVAILABLE`，`click` 同样不可用。以上交互全部由 `evaluate_script` 驱动真实 DOM 事件完成，读数是页面自身渲染出的文本；配色、字号、重叠这类只能靠看的问题**没有验证**。


## A-4 对照区

跑完一轮 `normal` 任务后点「跑一次对照」，页面会用与 `app/opencode.py:21-31` 相同的算法复算会话 id 与消息 id，然后直接问 OpenCode 侧三种取法。本轮实测（仓内真实客户端 + 本 mock）：

```
GET /session/{id}/diff                      -> 0 项   ← app/opencode.py:357 现在就是这个取法
GET /session/{id}/diff?messageID=<用户消息>  -> 1 项   ← 正确取法
GET /session/{id}/diff?messageID=<助手消息>  -> 0 项
```

三条读数与阶段 A 在真实 OpenCode 1.19.6 临时容器上的实测同形。

## 文件清单

| 文件 | 作用 |
| --- | --- |
| `mock_opencode.py` | 仿真 OpenCode 运行时：Basic Auth、`POST /api/session`、`GET /global/event`（SSE 服务器推送事件流）、`POST /api/session/{id}/prompt`、`GET /api/session/{id}/message`、`GET /session/{id}/diff`、`GET /path`、`POST /api/session/{id}/interrupt`，外加 `/__mock/*` 观测与开关（无鉴权、仅本机） |
| `docker-compose.demo.yml` | 独立栈定义（project 名 `hapdemo`） |
| `web/index.html`、`web/app.js` | 演示页（零构建，原生 fetch + ReadableStream + crypto.subtle） |
| `serve.py` | 演示页静态服务器 |
| `up.sh` / `down.sh` / `probe.sh` | 起栈 / 停栈 / 无浏览器端到端探针 |
| `.gitignore` | 挡住 `.env.demo`、`logs/`、`workspaces/`、`__pycache__/` |

## 已实测的契约要点（写 mock 时逐条对齐 `app/opencode.py`）

- 会话 id 与消息 id 是确定性哈希：`ses_` + sha256(`tenant\0agent\0session`)[:32]、`msg_` + sha256(`task_id`)[:32]（`app/opencode.py:21-31`）。这条让重试天然幂等。
- 事件流形状：`data: {"payload":{"type":…,"properties":{…}}}`，且 `properties.sessionID` 必须等于会话 id，否则整帧被丢弃（`app/opencode.py:87-105, 142`）。**本轮就踩过这个点**：mock 早期把会话 id 取下标取错，真实客户端的 `sessionID` 过滤器直接把事件全吃掉了，链子表现为静默卡死。
- 完成判定有三条路：助手消息带 `time.completed`、`session.idle`、`session.status.status.type=="idle"`（`app/opencode.py:158-185`）。
- diff 取法有两条：Hermes 现在不带参数（恒空），正确要带 `messageID=<用户消息 id>`。
- 中断成功是 `204` 无响应体（`app/opencode.py:269-270`）。
- `/v1/tasks/stream` 收的是同一个 `TaskCreate`：`mode` 仍受 `^(sync|async)$` 约束（`app/schemas.py:88`），流式与否只由端点决定，服务端在 `app/routes/tasks.py:137` 自己写死 `mode="async"`。**演示页第一版按直觉发 `mode:"stream"`，被 422 `string_pattern_mismatch` 挡下**——这条校验是有效的。
- 鉴权只认 `Authorization: Basic base64("opencode":口令)`；发 `Bearer` 得到 401，与真实 OpenCode 一致。

## 两个运维坑（改本目录代码前必读）

1. **单文件 bind mount 钉住 inode**：`mock_opencode.py` 以文件形式挂进容器，改完源码 `docker compose restart` **读不到新内容**（容器仍持有旧 inode）。`up.sh` 因此固定带 `--force-recreate`；手工改完要跑
   `docker compose -p hapdemo --env-file demo/.env.demo -f demo/docker-compose.demo.yml up -d --force-recreate opencode-mock`。
   本轮就出现过一次「改了没生效」的假读数——curl 显示 401 响应里没有 CORS 头，实为容器跑的是旧进程。
2. **mock 的所有响应都带 `Access-Control-Allow-Origin: *`**（含 401）：浏览器读跨源响应缺这个头只会抛笼统的 `TypeError: Failed to fetch`，看不到真实状态码，演示时无法区分「鉴权失败」与「跨域被拒」。


## 待验证（本目录没做也不该被当成做了）

1. 真实 OpenCode 1.19.6 + 真实 Token 的端到端——需要供应商 Token 投递、派生镜像预装 git、以及 N-1 的执行通道改法被点名。
2. `changes` 字段的非空落库展示——当前只证明「取不到」与「怎么取得到」，未证明真机能取到。
3. 多 Agent 并行路由（第二实例）——现役栈已有 `opencode-agent-2` 的形状，本 demo 未覆盖。
4. 附件上传→OpenCode 文件通道的链路——`_validate_coding_files` 与 `prompt.files` 未纳入本 mock 演示。
5. 演示数据残留：本轮起栈后 `hapdemo` 自己的 Postgres 里有 6 租户／6 Agent／12 任务（接口只回 Key 哈希前缀，明文不落库）。这些只在 `demo_postgres_data` 卷内，`demo/down.sh --purge` 连卷一起清；现役 `hermes-oc` 栈的数据与容器全程未被读写。
