# Hermes Agent Platform

首版提供：

- FastAPI 客户 API 与运营管理 API
- Agent 创建、查询、修改、停用和删除
- 同步 / 异步任务提交与状态查询
- 幂等任务提交
- API Key 租户认证与租户数据隔离
- PostgreSQL 持久化
- Celery + Redis 异步任务队列
- Alembic 数据库迁移
- OpenAI-compatible 模型调用适配器
- SSE 流式响应接口
- 租户 API Key 哈希存储
- 租户并发限额与工具目录
- 异步任务重试、退避与运行超时
- 异步任务 Webhook 回调与 HMAC 签名
- 租户隔离文件上传、下载和删除
- 会话记忆与长期记忆管理
- pgvector 语义检索、自动长期记忆提取、摘要压缩、90 天 TTL 和每 Agent 200 条上限
- 记忆分页、检索、统计、去重合并和会话级清理
- Hermes 助理请求与 OpenCode 编程请求自动分流
- 每 Agent 独立的 OpenCode 运行时及代码工作区绑定，并由管理接口给出路径一致性证据
- 租户停用／启用、并发限额修改与依赖检查后删除
- Prometheus 指标接口、可切换 JSON 的结构化日志与管理员操作审计日志
- 最小化 React 运营后台

## 启动完整环境

```bash
python scripts/setup_env.py
docker compose up --build
```

`setup_env.py` 只在 `.env` 不存在时生成强随机管理员 Key、OpenCode 密码和 Fernet 密钥，权限设为仅当前用户可读写；它不会打印密钥或覆盖已有配置。真实模型调用仍需自行配置 Hermes Provider（平台层模型服务商管理）的密钥。

如果 BuildKit 无法访问默认 PyPI，可在构建时指定可信的软件包索引，例如 `docker compose build --build-arg PIP_INDEX_URL=https://your-mirror.example/simple`。不要在构建参数或仓库文件中放入含凭据的 URL。

本仓库的 `docker-compose.yml` 是当前 Hermes/OpenCode 部署入口，API 默认绑定 `127.0.0.1:8000`；宿主机端口冲突时改 `.env` 里的 `API_PORT`／`POSTGRES_PORT`／`REDIS_PORT`／`WEB_PORT`，不必修改 Compose 文件。它不包含旧的 `hermes-platform` 部署；旧栈应独立管理，不能混用其管理员/租户凭据。

API 文档：<http://localhost:8000/docs>

运营后台有两种跑法。

开发模式（改动即时生效；仓库内没有 Vite 配置件，因此不存在开发代理，接口地址同样由构建期的 `VITE_API_URL` 决定）：

```bash
cd web
npm install
npm run dev
```

容器模式（把构建产物装进 Compose 环境，由独立的静态服务发布，不参与后端镜像）：

```bash
cd web && VITE_API_URL=http://127.0.0.1:18801 npm run build && cd ..
docker compose -f docker-compose.yml \
  -f deploy/docker-compose.agent2.example.yml \
  -f deploy/docker-compose.web.yml up -d --no-deps web
```

打开 <http://localhost:5173>。接口地址在构建期写死进产物：`VITE_API_URL` 不给就回落 `http://localhost:8000`，上面示例用的是 API 实际发布的宿主机端口（`API_PORT`，本栈现值 18801），改了端口要重新构建。三点约束：`deploy/docker-compose.web.yml` 只把宿主机 `127.0.0.1` 的 `WEB_PORT`（默认 5173）指向静态服务，不做公网发布；`web/dist` 以只读方式挂载，容器不写宿主，产物缺失时页面为 404，所以构建是前置步骤；页面来源必须落在 `CORS_ALLOWED_ORIGINS` 内，默认值已包含 `http://localhost:5173` 与 `http://127.0.0.1:5173`，改了 `WEB_PORT` 就要同步改白名单并重启 API，否则页面读接口会被跨源闸拦下。同一台机器上容器模式与 `npm run dev` 抢 5173：开发服务器会顺延端口，而顺延后的来源不在白名单内，二选一使用。

## 本地 API

```bash
python scripts/setup_env.py
pip install -e ".[test]"
uvicorn app.main:app --reload
```

配置 Hermes Provider（平台层模型服务商管理）：

```bash
export OPENAI_API_KEY="..."
export OPENAI_API_BASE="https://api.openai.com/v1"
```

Docker Compose 中，`OPENAI_API_KEY` 供 Hermes 助理模型使用；OpenCode 运行时使用独立的 `OPENCODE_AGENT_DEFAULT_API_KEY`。不要把 Agent 运行时密钥复用到 Hermes 或其他 Agent。部署前还必须在 `.env` 设置非空的 `ADMIN_API_KEY`、强随机 `OPENCODE_PASSWORD` 和 `POSTGRES_PASSWORD`（`python scripts/setup_env.py` 会一次生成三枚）。
`TASK_RETRY_LIMIT` 表示一个任务的**总执行次数上限**（含首次执行）：默认值 `3` 最多执行三次，即首次加两次重试。重试退避为 `TASK_RETRY_BACKOFF_SECONDS × 2^已重试次数`。重试期间任务状态保持 `running`，`result.metrics.attempt` 记录当前是第几次尝试，只有次数用尽才写 `failed`，因此轮询和 SSE 不会在中途看到假终态。任务命中 `TASK_MAX_RUNTIME_SECONDS` 软超时会被判为终态 `timed_out` 并立即投递 Webhook，不再重试。

平台管理员通过 `OPENAI_API_BASE` / `OPENAI_API_KEY` 配置默认聊天模型。用户可在 Web 管理页面的“Agent 模型与 API Token”区域输入自己的租户 API Key，为单个 Agent 选择平台默认、OpenAI、千问或 DeepSeek，并选择/填写模型 ID、设置该 Agent 专属 Token。每个 Agent 还可选择 `standard`、`high`、`max` 或 `auto` 推理档位；`auto` 不会切换模型，而是针对已选模型选择推理强度。`standard` 使用模型默认行为；架构/根因/跨模块等复杂信号或至少 1800 字符选 `max`，分析/比较/规划信号或至少 500 字符选 `high`，其余选 `standard`。只有已识别支持 `reasoning_effort` 的模型才会收到 `high`/`max` 参数；自动模式遇到未确认支持的模型会回退到 `standard`，手动选择则明确报错。任务请求可用 `model_tier` 覆盖 Agent 默认值。该档位只用于 Hermes 助理调用（包括混合任务中的助理步骤），不影响 OpenCode 编程任务。也可直接调用下方 Agent API。Token 使用 Fernet 加密后保存；UI 不会在浏览器持久化或再次显示 Token。启用此功能前，需生成 `MODEL_CREDENTIAL_ENCRYPTION_KEY` 并将**同一个密钥**安全配置给 API 与 Worker；密钥丢失会导致已保存的 Token 无法解密。切换 Agent 回 `platform` 可恢复平台默认模型。

```bash
# 生成一次并安全保管 Fernet 密钥（不要提交到仓库）
python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'

# 用户用自己的租户 API Key 为某个 Agent 选择千问
curl -X PUT http://localhost:8000/v1/agents/<agent-id>/model-provider \
  -H "Authorization: Bearer <tenant-api-key>" \
  -H "Content-Type: application/json" \
  -d '{"provider":"qwen","model":"qwen-plus","model_tier":"auto","api_token":"<qwen-api-token>"}'
```

可选 `provider` 为 `platform`、`openai`、`qwen`、`deepseek`；`GET /v1/agents/model-providers` 提供各 Hermes Provider 的常用模型建议，`model` 可填写对应厂商实际支持的其他模型 ID。`GET /v1/agents/{agent_id}/model-provider` 只返回 provider、模型名和 Token 是否已配置，不会暴露密钥。该 Agent 配置用于 Hermes 助理调用；OpenCode 编程运行时的 OpenCode Provider（运行时层模型 API 配置）与密钥仍由管理员按独立运行时配置。记忆 Embeddings 仍使用平台默认配置。

`GET /v1/models` 的聊天目录逐条派生自 `model_providers` 行（启用行的 `models` ∪ `default_model`，写成 `<厂商>/<型号>`），Embeddings 展示项来自 `EMBEDDING_MODEL`；目录没有第二份手工副本，改厂商行的型号清单就是改目录。默认即为准入闸（`ENFORCE_MODEL_CATALOG=true`）：创建或修改 Agent 时型号不在派生目录内返回 422，错误信息里列出当前目录；派生目录为空（没有任何启用行声明型号）返回 503，并点名厂商表与这个开关两处来源。内置 `platform` 行声明 `gpt-4o-mini`，读取厂商清单时会把内置默认型号补进尚未声明任何型号的内置行。置 `ENFORCE_MODEL_CATALOG=false` 才退回只展示不拦截：此时建 Agent 可填任意厂商侧模型串，厂商行不再是准入约束。响应体的 `enforced` 字段告诉调用方当前是否处于准入模式。

记忆模块默认使用 `text-embedding-3-small` 生成 1536 维向量。启用向量检索和自动提取需要配置兼容 OpenAI 的聊天与 Embeddings API；容器环境已使用 pgvector PostgreSQL 镜像并在迁移中启用扩展。可通过 `EMBEDDING_MODEL`、`MEMORY_AUTO_EXTRACT`、`MEMORY_TTL_DAYS` 和 `MEMORY_MAX_LONG_TERM_ENTRIES` 调整行为。

记忆 API 支持 `GET /v1/memory?agent_id=...&q=...&offset=0&limit=50` 分页与语义检索、`GET /v1/memory/stats?agent_id=...` 统计、`DELETE /v1/memory/clear?agent_id=...&scope=session` 清理，以及 `DELETE /v1/memory/sessions/{session_id}?agent_id=...` 删除会话记忆。长期记忆过期项在访问时自动清理。

## Hermes 与 OpenCode 编程路由

普通助理请求由 Hermes 使用 Agent 配置的模型和记忆；识别为编程类的请求会交给 OpenCode，并以异步任务执行。任务请求可用 `route: "auto" | "assistant" | "coding"` 覆盖自动分类。`auto` 可按顺序拆分明确连接的混合请求，最多 8 个路由段；编程任务支持 OpenCode 会话、附件、Hermes 会话记忆、变更差异、任务状态和取消。

分类规则本身可替换：设 `ROUTING_RULES_FILE=/path/rules.json` 后，`app/routing.py` 在导入时读取该 JSON，缺省的键沿用内置正则，允许的键为 `code_action`、`code_creation_request`、`code_context`、`code_file_or_trace`、`mixed_request_separator`（均为正则字符串）和 `max_mixed_request_steps`（整数且 ≥2）。留空或整行缺省即用内置规则。文件不存在、不是 JSON 顶层对象、含未知键、值类型不对或正则非法时，进程在导入阶段直接报 `RuntimeError` 并指出文件名与键名，不会退回内置规则悄悄跑。上线前用同数据集给候选规则打分：`python scripts/evaluate_routing.py --rules-file /path/rules.json --min-accuracy 0.9`，通过后再启用。`docker-compose.yml` 已把该变量透传给 API 与 Worker，但容器内还必须有这个文件：需在 override 里给两个服务加该文件的只读挂载，只给变量不给挂载会让进程在导入期报文件不存在而起不来。

先复制 `.env.example` 为 `.env`，设置非空的 `ADMIN_API_KEY`、强随机 `OPENCODE_PASSWORD`、`POSTGRES_PASSWORD` 和 OpenCode 模型密钥 `OPENCODE_AGENT_DEFAULT_API_KEY`，并为 Agent 准备独立工作区。默认 Compose 把同一个宿主目录 `./workspaces`（`OPENCODE_HOST_WORKSPACE_ROOT`）分别挂载给 API（只读，容器内 `/workspace`）和每个 OpenCode 容器（读写，容器内 `/workspace`）；因此后台登记的相对路径 `default` 在两侧都指向 `./workspaces/default`。`OPENCODE_WORKSPACE_ROOT` 是 API 侧校验登记路径用的根，`OPENCODE_WORKSPACE_MOUNT` 是 OpenCode 侧同一棵树的根，Hermes 用后者把登记路径拼成会话工作目录。OpenCode 服务只连接自己的 Agent 网络；Hermes API 和 Worker 同时连接应用网络与该 Agent 网络，避免代码容器直接访问 PostgreSQL、Redis 或其他 Agent 的 OpenCode 容器。默认只有一个 OpenCode 服务，因此只适合绑定给一个 Agent。PostgreSQL、Redis 和 API 的宿主机端口只绑定 `127.0.0.1`，端口号通过 `POSTGRES_PORT`、`REDIS_PORT`、`API_PORT` 调整，无需修改 `docker-compose.yml`。

```bash
curl -X PATCH http://localhost:8000/v1/admin/agents/<agent-id>/coding-runtime \
  -H "Authorization: Bearer <admin-api-key>" \
  -H "Content-Type: application/json" \
  -d '{"workspace_path":"default","opencode_url":"http://opencode:4096"}'
```

严格隔离要求**每个 Agent 使用独立 OpenCode 服务、独立工作区挂载和独立模型密钥**；不能让多个 Agent 共用同一运行时，因为代码执行工具可以访问该容器内的文件。新增 Agent 时，为它配置独有的工作区目录、OpenCode 服务和 `OPENCODE_AGENT_<N>_API_KEY`，并将服务主机名加入 `OPENCODE_RUNTIME_HOSTS`。登记接口会校验工作区路径、运行时允许主机，并阻止同一运行时 URL 被重复绑定。编程任务用哪个 OpenCode Provider 和哪个模型，只由部署环境两项配置决定：`OPENCODE_MODEL` 写成 `provider/model` 或 `provider/model#variant` 时前缀即 OpenCode Provider 标识；只写模型名时 OpenCode Provider 取 `OPENCODE_PROVIDER`（默认 `hermes`）；模型优先取该 Agent 的 `model` 业务配置，业务配置为空才回落到 `OPENCODE_MODEL` 的模型段，两者都空则报错并点名两处来源。API 与 Worker 共用同一份解析规则，不存在两处配置。该标识必须能在 OpenCode 侧的配置文件里解析到，而 OpenCode 1.19.6 **不读**环境变量 `OPENCODE_CONFIG_CONTENT`，生效通道是配置卷里的 `/root/.config/opencode/opencode.json`（模板见 `deploy/opencode.provider.example.json`，投递到 `opencode_config`／`opencode_agent_<N>_config` 卷后需重建该运行时才加载）。该文件的 `env` 指向的密钥变量名即运行时容器的 `OPENAI_API_KEY`；它为空或不存在时该 OpenCode Provider 不会进入启用视图，轮次报 `Model unavailable`。轮换密钥后需重建相应 OpenCode 服务。

多 Agent Compose 部署采用手动方式，不会由 Hermes 自动创建容器。第二个实例的服务和独立网络示例见 [docker-compose.agent2.example.yml](./deploy/docker-compose.agent2.example.yml)：

```bash
# .env 中添加：
OPENCODE_RUNTIME_HOSTS=opencode,opencode-agent-2
OPENCODE_AGENT_2_API_KEY=<agent-2-provider-key>

docker compose -f docker-compose.yml \
  -f deploy/docker-compose.agent2.example.yml up -d
```

先创建目录再登记：`mkdir -p workspaces/agent-2`，随后用 `workspace_path: "agent-2"` 和 `opencode_url: "http://opencode-agent-2:4096"` 绑定第二个 Agent。继续增加 Agent 时，复制示例服务，使用新的工作区目录、数据卷和专属网络，并把该网络加入 API 和 Worker；不要把 OpenCode 服务加入共享的默认应用网络。管理员可通过 `GET /v1/admin/agents/{agent_id}/coding-runtime` 检查运行时认证和 API 是否可达。该接口同时返回 `workspace_evidence`：后台登记的相对路径、API 容器内解析出的实际目录及其是否存在、Hermes 请求 OpenCode 使用的会话工作目录、OpenCode 自己上报的会话目录与服务端目录，以及 `consistent`／`mismatch`／`unverified` 判定，用来把「登记路径＝容器实际挂载」从人工核对变成接口证据。

Compose 默认固定到已验证的 OpenCode `1.19.6`；升级时应显式修改 `OPENCODE_IMAGE` 并重新执行容器级验收。管理端 `GET /v1/admin/overview` 会返回接近或达到 OpenCode 并发上限的 Agent 容量告警；任务结果包含执行耗时、尝试次数，以及 OpenCode 返回的 token/cost 信息（若上游厂商提供）。

编程 SSE 连接 OpenCode 全局事件流并发送 `event: token` 增量，任务完成后发送 `event: result`；任务状态仍可通过任务 API 查询。工作区路径一致性不再依赖人工核对，由 `GET /v1/admin/agents/{agent_id}/coding-runtime` 的 `workspace_evidence` 给出两侧读数与判定结论；判定为 `unverified` 只表示该 Agent 还没有在 OpenCode 里创建过会话，跑过一次编程任务后即可复读到实际目录。

## 幂等、回调出网与数据完整性

- 幂等键有数据库兜底：`Idempotency-Key` 写入 `tasks.idempotency_key`，迁移 `20261217_010` 建 `uq_tasks_tenant_idempotency` 部分唯一索引（同租户、键非空时唯一）。并发提交同一把键时，后到的插入被索引拒绝，接口回滚后按 `created_at, id` 取最早那条返回，不再抛 500，也不会产生两条同键任务。迁移前已存在的重复键，保留最早一条、其余置空键，任务行与结果都不删。
- Webhook 目标是出网入口，按 SSRF 处理。受理时先做字面检查：只允许 `http`/`https`，拒绝 `localhost`、`.localhost` 结尾的主机和字面 IP 里的私网／回环／链路本地／保留／组播／未指定地址（含 IPv4 映射的 IPv6 形式）。投递时（Worker 内）再解析一次域名并逐个地址复核，堵住「域名指内网」这条受理期看不见的通道。解析失败按拒绝处理，回调不投递。内网自建接收端（如 `10.x` 的服务）需要显式设 `WEBHOOK_ALLOW_PRIVATE_NETWORKS=true` 才放行；开启后字面与解析两层检查一并跳过，因此只应在受控网络里用。投递层不做二次解析：`resolve_webhook_target()` 解析一次、逐个地址复核后，用被校验的那个地址重建请求 URL（`Host` 仍写原权威名，https 另设 `sni_hostname` 让 SNI 与证书校验都落在原主机名上），连接阶段拿到的就是这个已校验地址，校验与建连之间不存在 DNS 重绑定时间窗；投递同时关掉重定向（`follow_redirects=false`），接收端不能靠 3xx 把连接跳到内网。
- 库内引用完整性由迁移 `20261217_011` 补齐：`agents.tenant_id`、`tasks.tenant_id`、`tasks.agent_id`、`file_assets.tenant_id`、`memory_sessions.{tenant_id,agent_id}`、`memory_entries.{tenant_id,agent_id,memory_session_id}` 全部建外键，`ON DELETE CASCADE`。此前这些列没有任何约束，任务可以挂在已删除的 Agent 下。管理员删除租户仍先返回 409 并逐项报数，不会触发级联。加约束前需确认库里无孤儿行（`SELECT count(*) FROM tasks k LEFT JOIN agents a ON a.id=k.agent_id WHERE a.id IS NULL` 之类查询逐表为零），否则 `alembic upgrade head` 会失败并指出表名。
- API、Worker、migrate 容器以 `10001:10001` 运行（`Dockerfile` 的 `HERMES_UID`/`HERMES_GID` 构建参数可改，`docker-compose.yml` 已透传同名环境变量）。从旧版本升级时，已存在的 `file_storage` 卷属主还是 root，非 root 进程写不进上传目录，需先改一次属主：`docker run --rm -u 0 -v <project>_file_storage:/d alpine chown -R 10001:10001 /d`。宿主目录 `./workspaces` 给 API 的是只读挂载，不参与写入。

## 认证边界与可观测性

- 租户 API 面（`/v1/agents`、`/v1/tasks`、`/v1/memory`、`/v1/files`）只接受租户 API Key。管理员 Key 不再自动落到某个租户：用它访问租户 API 面必须显式带 `X-Tenant-Id`，否则返回 403，且每次借用都会写入审计日志；用租户 Key 附带不匹配的 `X-Tenant-Id` 同样返回 403。
- 缺少或格式错误的 `Authorization` 头一律返回 401，不再落到 FastAPI 参数校验的 422；422 只用于请求体或查询参数校验失败。
- `GET /metrics` 需要管理员 Key，输出 Prometheus 文本格式：HTTP 请求计数与耗时（按方法、路径分组、状态码）、任务状态分布、租户数、Agent 数、已绑定 OpenCode 运行时的 Agent 数。
- `LOG_FORMAT=json` 让 API 与 Worker 输出结构化日志（时间、级别、logger、消息，外加 `task_id`、`tenant_id`、`agent_id`、`attempt`、`duration_ms` 等上下文字段）；审计事件走 `hermes.audit` logger，字段包含 `audit_event`、`actor` 与对象 ID。日志与审计输出不含任何密钥、Token 或模型凭据。
- `CORS_ALLOWED_ORIGINS` 控制允许跨域的前端来源，逗号分隔；默认只放行 `http://localhost:5173` 与 `http://127.0.0.1:5173`，不再是全放通。留空则所有浏览器来源被拒。

## 租户管理

创建租户需要管理员 Key：

```bash
curl -X POST http://localhost:8000/v1/admin/tenants \
  -H "Authorization: Bearer <admin-api-key>" \
  -H "Content-Type: application/json" \
  -d '{"name":"Demo","api_key":"demo-api-key-123456","concurrency_limit":100}'
```

停用／启用租户、修改并发限额（限额在提交任务时生效；停用后该租户 Key 立即返回 401）：

```bash
curl -X PATCH http://localhost:8000/v1/admin/tenants/<tenant-id> \
  -H "Authorization: Bearer <admin-api-key>" \
  -H "Content-Type: application/json" \
  -d '{"status":"suspended","concurrency_limit":20}'
```

删除租户：该租户仍拥有 Agent、任务、文件或记忆时返回 409 并逐项给出数量，避免留下无主数据；确认无依赖后才会真正删除。

```bash
curl -X DELETE http://localhost:8000/v1/admin/tenants/<tenant-id> \
  -H "Authorization: Bearer <admin-api-key>"
```

## 验证

```bash
# 用例固定使用 SQLite 和管理员 Key `change-me`
ADMIN_API_KEY=change-me DATABASE_URL=sqlite+pysqlite:///./test.db pytest
```

`app/config.py` 会读取当前目录的 `.env`，所以仓库根存在按 Docker 填好的 `.env` 时，`OPENCODE_PASSWORD`、`MODEL_CREDENTIAL_ENCRYPTION_KEY`、`OPENAI_API_KEY` 等值会一并进入测试环境，使断言「未配置时应返回 503」的用例失败。上面两个内联环境变量是最小要求；要彻底隔离，可在干净检出中运行，或先临时移开 `.env`。运行结束后会留下 `test.db`（被 `.gitignore` 忽略，不进版本库），可自行删除。

GitHub Actions 入口见 `.github/workflows/ci.yml`：后端跑编译检查、pytest 与路由器准确率门禁，前端跑 `npm ci && npm run build`，另有一步用 `docker compose config` 校验主 Compose、第二 Agent 示例与后台静态服务覆盖件（`deploy/docker-compose.web.yml`）的组合能否解析和插值。

离线评估规则路由器及中英文标注集：

```bash
python scripts/evaluate_routing.py
```

评估输出准确率、混淆矩阵及分类 precision/recall；默认最低准确率门槛为 90%，可通过 `--min-accuracy` 调整。该小型固定数据集用于回归检查，不代表线上请求分布或线上误路由率。