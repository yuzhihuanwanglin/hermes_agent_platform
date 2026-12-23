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
- 两个独立入口的最小化 React 页面：管理员后台与租户工作台，共用组件与请求底层，不共用凭据

## 启动完整环境

```bash
python scripts/setup_env.py
docker compose up --build
```

`setup_env.py` 只在 `.env` 不存在时生成强随机管理员 Key、OpenCode 密码和 Fernet 密钥，权限设为仅当前用户可读写；它不会打印密钥或覆盖已有配置。真实模型调用仍需自行配置 Hermes Provider（平台层模型服务商管理）的密钥。

如果 BuildKit 无法访问默认 PyPI，可在构建时指定可信的软件包索引，例如 `docker compose build --build-arg PIP_INDEX_URL=https://your-mirror.example/simple`。不要在构建参数或仓库文件中放入含凭据的 URL。

本仓库的 `docker-compose.yml` 是当前 Hermes/OpenCode 部署入口，API 默认绑定 `127.0.0.1:8000`；宿主机端口冲突时改 `.env` 里的 `API_PORT`／`POSTGRES_PORT`／`REDIS_PORT`／`WEB_PORT`，不必修改 Compose 文件。它不包含旧的 `hermes-platform` 部署；旧栈应独立管理，不能混用其管理员/租户凭据。

API 文档：<http://localhost:8000/docs>

后台页面是两个独立的产品入口，各自一个 HTML 文件、各自一份产物，共用的只有组件与请求底层：

- 管理员后台 `/admin/`：系统总览、租户管理、模型厂商、OpenCode 运行时，页面只有管理员 API Key 输入框。
- 租户工作台 `/tenant/`：本租户的 Agent 模型与 API Token、长期记忆，页面只有租户 API Key 输入框。
- 根路径 `/` 是入口说明页，只有上面两个链接，不含表单，也不持有任何凭据。

两个入口把各自的 Key 分别写在当前标签页 `sessionStorage` 的 `admin_key`／`tenant_key` 里，另一个入口读不到它，关标签页即失效。页面有两种跑法。

开发模式（改动即时生效；`web/vite.config.js` 声明上面三个入口，仓库内没有开发代理，接口地址同样由构建期的 `VITE_API_URL` 决定）：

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

打开 <http://localhost:5173/admin/> 或 <http://localhost:5173/tenant/>。直接刷新这两个入口（含其子路径）不会 404、也不会掉回说明页：`deploy/nginx-web.conf` 为两者各写了目录映射，入口 HTML 一律 `no-store`，只有 `/assets/` 做 30 天缓存。接口地址在构建期写死进产物：`VITE_API_URL` 不给就回落 `http://localhost:8000`，上面示例用的是 API 实际发布的宿主机端口（`API_PORT`，本栈现值 18801），改了端口要重新构建。三点约束：`deploy/docker-compose.web.yml` 只把宿主机 `127.0.0.1` 的 `WEB_PORT`（默认 5173）指向静态服务，不做公网发布；`web/dist` 以只读方式挂载，容器不写宿主，产物缺失时页面为 404，所以构建是前置步骤；页面来源必须落在 `CORS_ALLOWED_ORIGINS` 内，默认值已包含 `http://localhost:5173` 与 `http://127.0.0.1:5173`，改了 `WEB_PORT` 就要同步改白名单并重启 API，否则页面读接口会被跨源闸拦下。同一台机器上容器模式与 `npm run dev` 抢 5173：开发服务器会顺延端口，而顺延后的来源不在白名单内，二选一使用。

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

每个 OpenCode 运行时容器都以 root 执行供应商返回的指令，又挂着可写的共用工作区，因此 `docker-compose.yml` 与第二实例示例件给两者加了同一组闸：`no-new-privileges`（不许再提权）、`mem_limit`（默认 1536m）、`pids_limit`（默认 256）、`cpus`（默认 4.0）。四个值都是天花板不是预留，按 12-20 实测的空闲驻留 222 MiB／13 进程放大留量得出，要调只改 `.env` 里的 `OPENCODE_MEM_LIMIT`／`OPENCODE_PIDS_LIMIT`／`OPENCODE_CPU_LIMIT`，两个容器共用同一组键、不各立默认值。工作区仍是一棵共用树，这三道闸限制的是失控时的资源与提权面，不构成 Agent 之间的文件隔离——严格隔离仍要独立服务、独立挂载、独立密钥。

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

部署后另有一次全量对账：`python scripts/check_workspace_mounts.py --project <compose 项目名>`（只读，不写库、不改容器）逐条比较登记的 `agents.coding_workspace` 与该 Agent 对应 OpenCode 容器的实际 bind mount 源目录，输出 `OK=<一致数> DRIFT=<不一致数> UNPROVEN=<无法取证数>`，只要 DRIFT 或 UNPROVEN 非零就退出码 1，可直接作为部署验收步骤；它按 compose 标签 `com.docker.compose.service` 与网络别名定位容器，不按容器名猜。

## 幂等、回调出网与数据完整性

- 幂等键有数据库兜底：`Idempotency-Key` 写入 `tasks.idempotency_key`，迁移 `20261217_010` 建 `uq_tasks_tenant_idempotency` 部分唯一索引（同租户、键非空时唯一）。并发提交同一把键时，后到的插入被索引拒绝，接口回滚后按 `created_at, id` 取最早那条返回，不再抛 500，也不会产生两条同键任务。迁移前已存在的重复键，保留最早一条、其余置空键，任务行与结果都不删。
- Webhook 目标是出网入口，按 SSRF 处理。受理时先做字面检查：只允许 `http`/`https`，拒绝 `localhost`、`.localhost` 结尾的主机和字面 IP 里的私网／回环／链路本地／保留／组播／未指定地址（含 IPv4 映射的 IPv6 形式）。投递时（Worker 内）再解析一次域名并逐个地址复核，堵住「域名指内网」这条受理期看不见的通道。解析失败按拒绝处理，回调不投递。内网自建接收端（如 `10.x` 的服务）需要显式设 `WEBHOOK_ALLOW_PRIVATE_NETWORKS=true` 才放行；开启后字面与解析两层检查一并跳过，因此只应在受控网络里用。投递层不做二次解析：`resolve_webhook_target()` 解析一次、逐个地址复核后，用被校验的那个地址重建请求 URL（`Host` 仍写原权威名，https 另设 `sni_hostname` 让 SNI 与证书校验都落在原主机名上），连接阶段拿到的就是这个已校验地址，校验与建连之间不存在 DNS 重绑定时间窗；投递同时关掉重定向（`follow_redirects=false`），接收端不能靠 3xx 把连接跳到内网。
- 库内引用完整性由迁移 `20261217_011` 补齐：`agents.tenant_id`、`tasks.tenant_id`、`tasks.agent_id`、`file_assets.tenant_id`、`memory_sessions.{tenant_id,agent_id}`、`memory_entries.{tenant_id,agent_id,memory_session_id}` 全部建外键，`ON DELETE CASCADE`。此前这些列没有任何约束，任务可以挂在已删除的 Agent 下。管理员删除租户仍先返回 409 并逐项报数，不会触发级联。加约束前需确认库里无孤儿行（`SELECT count(*) FROM tasks k LEFT JOIN agents a ON a.id=k.agent_id WHERE a.id IS NULL` 之类查询逐表为零），否则 `alembic upgrade head` 会失败并指出表名。
- API、Worker、migrate 容器以 `10001:10001` 运行（`Dockerfile` 的 `HERMES_UID`/`HERMES_GID` 构建参数可改，`docker-compose.yml` 已透传同名环境变量）。从旧版本升级时，已存在的 `file_storage` 卷属主还是 root，非 root 进程写不进上传目录，需先改一次属主：`docker run --rm -u 0 -v <project>_file_storage:/d alpine chown -R 10001:10001 /d`。宿主目录 `./workspaces` 给 API 的是只读挂载，不参与写入。

## 模型用量计量口径

- 计费单位＝一次「被配额闸门放行且拿到完整答复」的模型调用，落一条账行；厂商没给出答复的调用一行不落。一次调用内部的厂商降级不额外产生账行，只写进该行 `attempt_count`（这次调用真拨了几次厂商），实际答复的厂商另记在 `answering_provider`。
- Celery 整次重跑只有拿到答复那一轮落账：未终态的失败轮次一行不落（任务行保持 `running`、完成时间置空），因此**一个任务最多一条账行**。写账点全仓只有两处——异步与编程后端共用的成功分支 `app/execution.py`、对话流式收尾 `app/routes/tasks.py`，两处都调 `record_usage_event`——写账与终态在同一次提交发布，不出现「已扣额但还在跑」或「已判失败却已扣额」两种形状；被取消或客户端走开的答复不计费。
- 数据库唯一键定档＝`UNIQUE(task_id)`（`usage_events` 表）。先前拟议的 `(task_id, attempt)` 作废：表里没有 `attempt` 这一列，只有含义不同的 `attempt_count`，而且该键只能限制同一 attempt 重复，挡不住一个任务落多行。业主裁定不引入按尝试计量的模型；将来若确实需要，另行设计，不提前混入本键。
- 已裁定接受的两条边界：`task_id` 可空，PostgreSQL 与 SQLite 都把 NULL 视为互不相等，唯一键不约束 `task_id` 为空的行；`usage_events.task_id` 的外键动作是 `SET NULL`，删除任务会保留历史账行但失去任务关联。这两条是既定口径，不是待修缺陷。
- 库层唯一键**未启用**：业主 12-20 裁定迁移 `20261220_018` 暂停、不执行也不装载，`app/models.py` 里同名的索引声明已撤回；该件里「保留最早一条、其余把 `task_id` 置空」的收敛规则同批不予批准，不得当作历史账目的处理规则。该迁移件现放在 Alembic（数据库版本管理工具）的扫描路径之外（`migrations/parked/`），`alembic heads` 只报 `20261219_017`，`charged_product_id` 那一列仍由 017 落库。**现役库与工作树都没有数据库层的「一任务一账」约束**，该保证目前只在代码层，两者不得混称。
- 历史重复的前置读数保留为证据：12-20 01:0x 对现役库只做 `SELECT`，实测 `usage_events` 10 行、重复 `task_id` 分组 0 组；按裁定不为验证去重而人为制造生产数据，重新装载这支迁移需要单独的迁移授权。
- 重复落账按幂等实现，且不只靠捕获异常：写账点先读该任务是否已有账行，已有就直接返回成功——不发第二次插入，也不改写已落的词元与金额。两个工作进程同时读到空时，写账点先对任务行取 `SELECT … FOR UPDATE` 行锁把后者挡到前者提交之后再读（该语句只在 PostgreSQL（生产库引擎）发锁，SQLite 上退化为库文件级单写者），库层唯一索引兜底已按上述裁定撤下，而捕获分支只在「该任务确实已有账行」时算成功，其余完整性错误（外键一类）照旧记 `usage_event_write_failed` 并返回失败，不会把无关故障伪装成幂等成功。已经交付给客户端的答复不因约束异常被改判成任务失败，只在账行旁留 `usage_write_failed` 标记。
- 平台内部 AI 调用（长期记忆的合并、抽取、压缩三处，见 `app/memory.py`）不计入租户配额，业主裁定＝不扣租户账。但仓内目前也没有任何独立成本统计（无账行、无调用次数、无词元与耗时读数），因此「平台内部 AI 调用成本统计」登记为待设计项，需明确：落点（独立成本表或其他）、厂商调用次数、输入与输出词元、调用耗时、失败调用如何记录，以及与租户账和 `UNIQUE(task_id)` 的隔离关系。不得把平台内部调用混入租户配额。
- 流式答复按 0 词元落账为业主接受的口径（厂商不在数据流里回用量，账行以 `vendor_reported_usage=False` 标出），即流式账单按次不按量。编码任务的两种入口现在落同一条账：流式入口（`coding_event_stream`）只转发进度，任务行按 `mode="async"` 创建并带准入快照，账仍由 Worker 侧 `app/execution.py` 的成功分支写，因此「SSE 断了就不计费」不成立；`coding_event_stream` 自身没有写账点，全仓写账点仍是两处。
- 本节只记录已裁定的口径；各轮实测读数一律见 `docs/model-marketplace-plan.md` 的计量轮次章节（该件当前未纳入版本控制，故口径正文以本节为准）。现况分三层，不得混称：**代码层**——幂等读账、行锁、写账与终态同一次提交、计数器从账表现算，已在工作树并装载进现役；**数据库层**——「一任务一账」的唯一键**不在生产库也不在工作树**，迁移件 `20261220_018` 按业主裁定停在 Alembic 扫描路径之外（`migrations/parked/`），`app/models.py` 的同名索引声明已撤回，`charged_product_id` 那一列由 `20261219_017` 落库并在册；**验证层**——真并发、回滚配对与级联三条断言写成只在 PostgreSQL（生产库引擎）上生效的仓内用例（`tests/test_postgres_paths.py`，该件尚未纳入版本控制，CI（持续集成流水线）的数据库矩阵要等它提交后才会真的跑到），真实厂商接线上尚未做过计量验证。
- 那两枚用量计数器**从账表现算**，不是进程内存数：`GET /metrics` 在处理该请求的数据库会话里对 `usage_events` 按「厂商 × 计费产品」求和（`app/marketplace.py` 的 `usage_counter_series`），谁落的账都读得到。落账跑在 Celery（异步任务工作进程）里而 `/metrics` 只由 API（接口服务进程）提供，早先「写完账只自增本进程内存计数器」的形状在双进程下必然读成 0，容器重启还会把累计清零，所以那套机制（含数据库会话的提交事件钩子）已删除。分组键与用量看板、配额窗口同源：取 `charged_product_id`（准入闸门判定的那个产品），为空回落实际答复的产品，两者都空记 `product="unlisted"`——同一次调用在计数器、看板、被它扣减的配额窗口三处读同一个数。金额为空的账行（未定价产品、厂商没报用量）出一行 0 值金额而不是没有这行；两枚计数器的 `# TYPE`（类型声明）头在零账时同样在册。其余计数器（HTTP 请求数与耗时）仍是进程内存、多副本各算各的，本口径只覆盖这两枚用量计数。

## 认证边界与可观测性

- 租户 API 面（`/v1/agents`、`/v1/tasks`、`/v1/memory`、`/v1/files`）只由租户 API Key 认证。管理员 Key 不能冒充租户：`app/auth.py` 的 `get_tenant` 一旦认出管理员 Key 就直接写审计事件 `admin_key_tenant_route_rejected` 并返回 403，不看请求体、也不接受任何头部来换身份；原先「管理员 Key ＋ `X-Tenant-Id` 即可代租户操作」的分支已删除，没有保留开关。租户 Key 附带不匹配的 `X-Tenant-Id` 同样返回 403。管理员侧的租户操作只覆盖 `/v1/admin/*` 已声明的接口（租户增删改查、系统总览、Agent 列表、运行时绑定），租户的 Agent 模型配置与长期记忆不在管理员面提供。
- 缺少或格式错误的 `Authorization` 头一律返回 401，不再落到 FastAPI 参数校验的 422；422 只用于请求体或查询参数校验失败。
- 密钥被拒的次数有滑动窗口上限（`app/throttle.py`）：同一个客户端地址在 `AUTH_FAIL_WINDOW_SECONDS`（默认 60 秒）内被拒达到 `AUTH_ADMIN_FAIL_LIMIT`（默认 10 次）或 `AUTH_TENANT_FAIL_LIMIT`（默认 30 次）后，后续请求在比对任何密钥之前直接返回 429，并带 `Retry-After` 秒数与点名这两个开关的说明。管理员面与租户面各算各的桶，一个地址刷租户接口锁不住后台。只有**被拒的**密钥才盖章，用对 Key 的正常流量不占额度；置 0 即关掉对应一档。三条边界要知悉：计数住在 API 进程内存里，多副本各算各的；地址取 `X-Forwarded-For` 的**最后一个非空值**、且仅当 `TRUST_FORWARDED_FOR=true`——只信一跳：追加式反代会把客户端自报的地址留在最前段，取首段等于让任何人自称地址另开一个桶；直连公网要置 `false`，否则表头由客户端全权决定；已封住的地址即使带正确 Key 也要等窗口过去，这是「先判定再比密钥」的既定代价。审计事件 `auth_throttled` 只记地址的 12 位散列，不记明文 IP。
- `GET /metrics` 需要管理员 Key，输出 Prometheus（监控指标时序库与抓取协议）文本格式：HTTP 请求计数与耗时（按方法、路径分组、状态码）、任务状态分布、租户数、Agent 数、已绑定 OpenCode 运行时的 Agent 数，以及**从账表现算**、按计费产品与厂商分组的用量累计（`hermes_usage_tokens_total`、`hermes_usage_cost_minor_units_total`）——这两枚跨进程可见，口径见上一节「模型用量计量口径」。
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
# 本机口径：SQLite 加管理员 Key `change-me`
ADMIN_API_KEY=change-me DATABASE_URL=sqlite+pysqlite:///./test.db pytest

# 换引擎跑同一套用例（行锁、外键级联、部分唯一索引只有在库上才真被判定）
ADMIN_API_KEY=change-me DATABASE_URL=postgresql+psycopg://hermes:ci-postgres@127.0.0.1:5432/hermes pytest
```

`tests/test_postgres_paths.py` 按 `DATABASE_URL` 的前缀决定跑还是整份跳过：SQLite 档里 `SELECT ... FOR UPDATE` 不发加锁语句、外键默认不强制、pgvector 的距离算子不存在，这三类断言会恒过，所以它们只在 PostgreSQL 档判红，跳过原因里点名了要设的变量名。

`app/config.py` 会读取当前目录的 `.env`，所以仓库根存在按 Docker 填好的 `.env` 时，`OPENCODE_PASSWORD`、`MODEL_CREDENTIAL_ENCRYPTION_KEY`、`OPENAI_API_KEY` 等值会一并进入测试环境，使断言「未配置时应返回 503」的用例失败。上面两个内联环境变量是最小要求；要彻底隔离，可在干净检出中运行，或先临时移开 `.env`。运行结束后会留下 `test.db`（被 `.gitignore` 忽略，不进版本库），可自行删除。

GitHub Actions 入口见 `.github/workflows/ci.yml`：后端作业按 `db: [sqlite, postgres]` 跑两次同一套用例，PostgreSQL 档用与现役同镜像的 `pgvector/pgvector:pg16` 服务容器，并在跑测试之前先 `alembic upgrade head`——这把「head 迁移能不能落库」变成常跑断言，此前迁移只在部署机上被 compose 的 migrate 作业跑过。另有前端 `npm ci && npm run build`、路由器准确率门禁，以及一步用 `docker compose config` 校验主 Compose 与三份覆盖件（第二 Agent、ECS、后台静态服务）的组合能否解析和插值，同一步还跑 `scripts/check_catalog_gate.py` 对账八项档位键：每项的期望值写死在脚本里（不由 `app.config.settings` 反推，否则漂移的默认值会给自己判过），逐项核对代码默认、两份 env 模板、主 Compose 的转发位与仓外 `deploy.env`。覆盖编排件按叠加语义允许省略——省略即继承基础件的值，但写出矛盾值照样判红。两处按裁定例外：`TRUST_FORWARDED_FOR` 的代码默认是 `false`（直连部署不可信 `X-Forwarded-For`，见 `app/config.py` 该字段上方注释）而各部署家为 `true`；`deploy/ecs.env.example` 不列 `WEBHOOK_ALLOW_PRIVATE_NETWORKS`（代码默认已等于强制值，该文件自己的 12-20 注记记录了这次省略）。其余任何缺位或异值即判红，部署机上可直接 replay 同一支脚本。

离线评估规则路由器及中英文标注集：

```bash
python scripts/evaluate_routing.py
```

评估输出准确率、混淆矩阵及分类 precision/recall；默认最低准确率门槛为 90%，可通过 `--min-accuracy` 调整。该小型固定数据集用于回归检查，不代表线上请求分布或线上误路由率。