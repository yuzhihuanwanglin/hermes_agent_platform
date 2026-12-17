# Hermes + OpenCode 未完成需求清单

## 目标与范围

此前确认的目标：

1. Hermes 是统一入口，继续处理简单助理请求。
2. 编程请求交给 OpenCode 执行。
3. 每个 Agent 使用独立 OpenCode 运行实例和独立工作区，不能跨 Agent 共享文件访问能力。

此方案通过 OpenCode HTTP API 和独立运行容器集成，不把 OpenCode 源码复制进 Hermes。

## 当前已实现

- [x] 基于规则识别助理请求和编程请求，覆盖常见中英文请求。
- [x] 编程任务进入异步任务队列，由 Worker 调用 OpenCode 创建/复用会话、提交提示并等待结果。
- [x] OpenCode 会话和提示 ID 稳定生成，支持任务重试时复用请求身份。
- [x] 管理 API 支持为 Agent 绑定/移除工作区路径和 OpenCode URL。
- [x] 校验工作区路径位于 API 的工作区根目录、运行时主机位于允许列表，并阻止 URL 重复绑定。
- [x] 活动任务期间拒绝更改或移除运行时；Worker 执行前核对任务快照。
- [x] Compose 有一个 OpenCode 服务示例；文档说明该实例只适合绑定给一个 Agent。
- [x] 分类、客户端请求、管理 API 和异步路由有测试。

## 已完成的剩余功能

- [x] 选择 **Docker Compose 手动部署**；不向 Hermes API 暴露 Docker socket，也不自动创建容器。
- [x] 默认 Compose 中每个 OpenCode 服务只加入自己的 Agent 网络；API/Worker 加入对应网络，OpenCode 不加入共享默认应用网络。
- [x] 增加第二个 Agent 的 Compose overlay 示例，含独立工作区、数据卷和网络。
- [x] 管理 API 支持列出 Agent、检查运行时健康状态；后台可绑定、解绑并查看运行时状态。
- [x] OpenCode 运行中的任务可调用 interrupt；Worker 通过任务状态检查处理取消竞争。
- [x] 编程类 SSE 请求创建持久异步任务，发送状态/进度、OpenCode token 增量、最终文本和差异结果。
- [x] 返回 OpenCode 文件变更列表和补丁；差异不可用时在结果中明确返回 warning。
- [x] 编程任务可传入受租户校验、大小受限的附件；Agent 系统提示和 Hermes 会话/长期记忆作为上下文传入，并保存完成后的对话。
- [x] 请求支持 `route=auto|assistant|coding` 显式覆盖关键词分类。
- [x] 平台管理员可通过环境变量配置默认聊天模型；Agent 租户可在 API 和 Web 管理页面按 Agent 选择平台默认、OpenAI、千问或 DeepSeek，选择建议模型或输入自定义模型 ID，并设置自己的 API Token。
- [x] Agent 可选择 `standard` / `high` / `max` / `auto` 推理档位；`auto` 根据请求复杂度词项和长度选档，未确认支持 reasoning effort 的模型安全回退到 `standard`，手动请求不支持的档位会报错。档位仅作用于 Hermes 助理步骤，不作用于 OpenCode。
- [x] Agent API Token 使用 Fernet 加密后保存；响应仅返回 Token 是否已配置。异步任务快照只保存加密后的凭证。
- [ ] OpenCode 客户端已改为 `POST /api/session/{id}/prompt`，并按事件流中的 assistant `parentID` 关联提示；本轮新增的客户端测试尚未执行，真实 OpenCode 端到端仍待验收。
- [ ] 任务完成依赖 OpenCode 事件流的 assistant 完成/idle 事件；未使用此前实测返回 HTML 的 wait 路由。
- [ ] 会话差异请求已调整为 `GET /session/{id}/diff`；取消接口兼容成功响应的空 `204`。
- [x] `route=auto` 支持将明确连接的混合请求拆分为最多 8 个顺序子任务，合并相邻同路由段并合并结果；后续子任务可参考前序结果。
- [x] 记录任务执行尝试、耗时和成本字段；管理员概览包含 OpenCode 容量告警。
- [x] Compose 分离 Hermes 与各 OpenCode Agent 的模型密钥，并默认固定 OpenCode `1.19.6`。

## 尚未完成事项（按优先级）

### P0：OpenCode 编程任务真实端到端

- [ ] 配置一个可工作的 OpenAI-compatible 模型端点和凭据，在本地部署环境中验证；凭据只能通过环境变量或密钥管理系统提供，不得提交到仓库。
- [ ] 从 Hermes API 发起编程任务，验收完整链路：Worker 投递 `/prompt`、OpenCode event stream 返回 token、任务成功结束并持久化结果、返回文件差异。
- [ ] 验收同一链路上的失败与取消行为：任务取消能中断 OpenCode 执行，超时/模型错误能给出明确终态，重试不会重复写入或串用其他 Agent 的会话。
- 当前阻塞证据：本地 mock OpenCode 任务没有产生可观察的消息/token/result，最终触发 Celery `SoftTimeLimitExceeded`；临时运行时绑定已清理。Hermes 本地 mock 助理任务成功，OpenCode 客户端请求格式已有 1.19.6 单元测试覆盖，但这不等于真实模型端到端验收。2026-12-16 复核时，环境变量和本地 `.env` 均未配置模型/OpenCode 凭据，Docker 中没有运行的服务；因此真实供应商调用、差异返回以及真实模型下的失败/取消/重试验收仍未完成。

### P1：路由覆盖与质量评估

- [x] 增加 19 个中英文离线分类样例，覆盖助理、编程和易混淆请求；当前规则分类器通过全部样例，无需 API token。
- [ ] 用代表性的中英文请求集评估规则分类器的误路由；根据评估结果决定是否引入可配置语义分类器。规则层已可配置（`ROUTING_RULES_FILE` 覆盖五条正则与 `max_mixed_request_steps`，`scripts/evaluate_routing.py --rules-file` 用同一标注集给候选规则打分），语义模型分类器仍未引入；标注集为 `tests/routing_eval.json`（20 例，本轮实测计数），阈值默认 90%，不代表线上请求分布。
- [x] 明确复杂混合请求的行为：明确分隔的请求按原顺序执行，最多 8 个路由段并合并相邻同路由段；后续子任务获得前序结果作为不可信上下文。超出上限或含糊请求不拆分。

## 部署运维前提（当前采用手动 Compose 方案）

- [x] 每 Agent 运行时由管理员通过 Compose 手动部署；系统不自动创建/删除容器，也不暴露 Docker socket。这是已选定的部署方式，不是待实现功能。
- [ ] 每次部署时由管理员核对登记的工作区路径与对应容器 bind mount 一致。API 能校验路径范围、主机白名单和运行时健康状态，但不能证明容器实际挂载关系。
- [x] Compose 示例为每个 Agent 单独配置模型密钥环境变量；密钥轮换后需重建相应 OpenCode 服务。
- [x] 默认固定 OpenCode 镜像版本为 `1.19.6`。
- [x] 任务执行日志关联、重试尝试、耗时/成本字段和运行时容量告警已实现。
- [ ] 配置 `MODEL_CREDENTIAL_ENCRYPTION_KEY` 并将数据库升级至当前迁移 head（`20261217_011`）后，实测使用用户自有千问/DeepSeek Token 完成真实模型请求。密钥已配、数据库已在 `hermes-oc` 环境升级到 head；仍缺可用的千问/DeepSeek Token，故真实供应商端到端未验。当前自动化测试使用假凭证和 mock API，不会产生真实供应商调用（用假 Token 打真实端点会得到 HTTP 401，本轮已实测该失败路径）。

## 当前验证基线

- `pytest -q`：本分支早前一次运行 69 项通过，覆盖 OpenCode 客户端/API mock、Agent 级服务商/模型选择、Token 加密与任务凭证快照、路由、混合多段执行、取消、SSE、附件、租户隔离、容量告警和模型推理档位。2026-12-17 第二批改动（模型目录开关、幂等唯一索引、`config_snapshot` 回读与脱敏、Webhook 两层 SSRF、可配置路由规则、外键、容器非 root）之后未重跑：测试执行需业主逐次点名。
- 推理档位自动决策、未知模型回退、手动档位校验、任务结果元数据和 provider 参数映射测试通过。
- `docker compose config` 与第二 Agent overlay 静态校验通过（使用临时验证值满足必填环境变量）；`npm --prefix web run build` 通过（第二批改动未触碰 `web/`）。
- `python -m compileall -q app scripts migrations` 通过；Alembic head 为 `20261217_011`。
- `hermes-oc` 环境的 PostgreSQL 已应用至 `20261217_011`：`alembic_version` 读数 `20261217_011 (head)`，库内 9 条外键全部 `ON DELETE CASCADE`，`uq_tasks_tenant_idempotency` 为带 `WHERE idempotency_key IS NOT NULL` 的部分唯一索引。加约束前逐表实测孤儿行均为 0（`12/13/15/0/4/0` 行规模）。
- Docker 端到端已验证 API→Celery Worker→本地 mock 的助理任务；OpenCode 容器认证、版本、工作区挂载和网络隔离已实测。
- OpenCode 编程任务的真实模型推理、token SSE、文件差异与取消仍待可工作的模型端点完成端到端验收；本地 mock 流任务未观察到消息或 token，最终以 `SoftTimeLimitExceeded` 失败，真实供应商密钥未配置。
- 本轮修改后的 pytest 未运行：当前环境缺少 pytest，且依赖安装未获批准；因此新增/调整的测试代码与真实 API 合约均未验证通过。
- 本轮离线复核：OpenCode 客户端、异步任务入队、取消 API 和编程 SSE mock 测试共 7 项通过；它们不替代真实供应商端到端验收。

## 2026-12-17 第二批改动的实机复核

- 复核对象是运行中的 `hermes-oc` 栈（API 监听 `127.0.0.1:18801`），非 mock：镜像重建、容器重建后再取值。
- 任务提交与幂等：同一 `Idempotency-Key` 五路并发全部 202 且返回同一 `task_id`；另做 12 路并发，12 个 202、去重后 1 个任务、库内该键仅 1 行。直接对 `tasks` 插入同租户同键两行被 `uq_tasks_tenant_idempotency` 拒绝，同键跨租户允许。
- `config_snapshot` 回读：任务详情与列表均返回快照；带 Agent 自有 Token 的任务，接口出参用 `model_api_key_configured: true` 取代密文，列表与详情响应体里都搜不到 `model_api_key_encrypted` 与该 Token 片段（入库列仍保留密文，供 Worker 使用）。
- Webhook 受理层：`127.0.0.1`、`10.0.0.1`、`169.254.169.254`、`localhost`、`[::1]`、`[::ffff:127.0.0.1]`、`ftp://` 七类全部 400；`https://hooks.example.com` 与 `http://8.8.8.8` 返回 202，不再触发 500。
- Webhook 投递层（容器内，解析器用桩替换，不打真实 DNS）：解析到 `169.254.169.254` 拒绝、解析到公网地址放行、一条 A 记录为 `10.1.2.3` 的混合结果拒绝、解析异常拒绝；`resolve=False` 的受理路径不调用解析器。开 `WEBHOOK_ALLOW_PRIVATE_NETWORKS=true` 后两层检查一并放行。
- 模型目录：`GET /v1/models` 随 `AVAILABLE_MODELS` 变化，容器内以 `qwen-plus,deepseek-chat` 复跑得 `["qwen-plus","deepseek-chat","text-embedding-3-small"]`；`ENFORCE_MODEL_CATALOG=true` 时越界模型返回 422 并列出目录，目录内模型 201，`enforced` 字段如实反映开关。
- 路由规则外置：`ROUTING_RULES_FILE` 指向合法文件时按文件编译（`max_mixed_request_steps` 实测生效为 3），指向不存在文件／含未知键／非法正则时在导入期抛 `RuntimeError` 并报出文件名与键名；留空回落到内置规则，`scripts/evaluate_routing.py` 内置规则与 `--rules-file` 两种入口均跑通（内置准确率过 0.9 门槛）。
- 非 root：容器内 `id -u`/`id -g` 为 `10001`、`whoami=hermes`；升级前把既有的 `file_storage` 卷（实测 0 个文件）改属主到 10001。
- 外键行为：`DELETE /v1/agents/{id}` 返回 204，其名下任务行数由 1 变 0；事务内删除 Agent 后回滚，任务行数复原。API 与 Worker 最近日志中 `IntegrityError`／外键违反／重复键命中数为 0。
- 端到端仍未过的部分：真实模型推理与 OpenCode 编程链路（缺可用供应商 Token），助理任务在真实调用处得到 `OPENAI_API_KEY is not configured` 或供应商 401，属预期的失败路径证据。

