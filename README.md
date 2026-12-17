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
- 每 Agent 独立的 OpenCode 运行时及代码工作区绑定
- 最小化 React 运营后台

## 启动完整环境

```bash
python scripts/setup_env.py
docker compose up --build
```

`setup_env.py` 只在 `.env` 不存在时生成强随机管理员 Key、OpenCode 密码和 Fernet 密钥，权限设为仅当前用户可读写；它不会打印密钥或覆盖已有配置。真实模型调用仍需自行配置模型供应商密钥。

如果 BuildKit 无法访问默认 PyPI，可在构建时指定可信的软件包索引，例如 `docker compose build --build-arg PIP_INDEX_URL=https://your-mirror.example/simple`。不要在构建参数或仓库文件中放入含凭据的 URL。

本仓库的 `docker-compose.yml` 是当前 Hermes/OpenCode 部署入口，API 默认绑定 `127.0.0.1:8000`。它不包含旧的 `hermes-platform` 部署；旧栈应独立管理，不能混用其管理员/租户凭据。

API 文档：<http://localhost:8000/docs>

运营后台：

```bash
cd web
npm install
npm run dev
```

## 本地 API

```bash
python scripts/setup_env.py
pip install -e ".[test]"
uvicorn app.main:app --reload
```

配置模型供应商：

```bash
export OPENAI_API_KEY="..."
export OPENAI_API_BASE="https://api.openai.com/v1"
```

Docker Compose 中，`OPENAI_API_KEY` 供 Hermes 助理模型使用；OpenCode 运行时使用独立的 `OPENCODE_AGENT_DEFAULT_API_KEY`。不要把 Agent 运行时密钥复用到 Hermes 或其他 Agent。部署前还必须在 `.env` 设置非空的 `ADMIN_API_KEY` 和强随机 `OPENCODE_PASSWORD`。
`TASK_RETRY_LIMIT` 表示初次执行失败后的最大重试次数；默认值 `3` 最多执行四次（一次初始尝试加三次重试）。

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

可选 `provider` 为 `platform`、`openai`、`qwen`、`deepseek`；`GET /v1/agents/model-providers` 提供各服务商的常用模型建议，`model` 可填写服务商支持的其他模型 ID。`GET /v1/agents/{agent_id}/model-provider` 只返回 provider、模型名和 Token 是否已配置，不会暴露密钥。该 Agent 配置用于 Hermes 助理调用；OpenCode 编程运行时的供应商和密钥仍由管理员按独立运行时配置。记忆 Embeddings 仍使用平台默认配置。

记忆模块默认使用 `text-embedding-3-small` 生成 1536 维向量。启用向量检索和自动提取需要配置兼容 OpenAI 的聊天与 Embeddings API；容器环境已使用 pgvector PostgreSQL 镜像并在迁移中启用扩展。可通过 `EMBEDDING_MODEL`、`MEMORY_AUTO_EXTRACT`、`MEMORY_TTL_DAYS` 和 `MEMORY_MAX_LONG_TERM_ENTRIES` 调整行为。

记忆 API 支持 `GET /v1/memory?agent_id=...&q=...&offset=0&limit=50` 分页与语义检索、`GET /v1/memory/stats?agent_id=...` 统计、`DELETE /v1/memory/clear?agent_id=...&scope=session` 清理，以及 `DELETE /v1/memory/sessions/{session_id}?agent_id=...` 删除会话记忆。长期记忆过期项在访问时自动清理。

## Hermes 与 OpenCode 编程路由

普通助理请求由 Hermes 使用 Agent 配置的模型和记忆；识别为编程类的请求会交给 OpenCode，并以异步任务执行。任务请求可用 `route: "auto" | "assistant" | "coding"` 覆盖自动分类。`auto` 可按顺序拆分明确连接的混合请求，最多 8 个路由段；编程任务支持 OpenCode 会话、附件、Hermes 会话记忆、变更差异、任务状态和取消。

先复制 `.env.example` 为 `.env`，设置非空的 `ADMIN_API_KEY`、强随机 `OPENCODE_PASSWORD` 和 OpenCode 模型密钥 `OPENCODE_AGENT_DEFAULT_API_KEY`，并为 Agent 准备独立工作区。默认 Compose 将 `./workspaces` 以只读方式挂载到 API 的 `/workspace`，将 `./workspaces/default` 单独读写挂载到 OpenCode 的 `/workspace`。OpenCode 服务只连接自己的 Agent 网络；Hermes API 和 Worker 同时连接应用网络与该 Agent 网络，避免代码容器直接访问 PostgreSQL、Redis 或其他 Agent 的 OpenCode 容器。默认只有一个 OpenCode 服务，因此只适合绑定给一个 Agent。PostgreSQL、Redis 和 API 的宿主机端口仅绑定到 `127.0.0.1`。

```bash
curl -X PATCH http://localhost:8000/v1/admin/agents/<agent-id>/coding-runtime \
  -H "Authorization: Bearer <admin-api-key>" \
  -H "Content-Type: application/json" \
  -d '{"workspace_path":"default","opencode_url":"http://opencode:4096"}'
```

严格隔离要求**每个 Agent 使用独立 OpenCode 服务、独立工作区挂载和独立模型密钥**；不能让多个 Agent 共用同一运行时，因为代码执行工具可以访问该容器内的文件。新增 Agent 时，为它配置独有的工作区目录、OpenCode 服务和 `OPENCODE_AGENT_<N>_API_KEY`，并将服务主机名加入 `OPENCODE_RUNTIME_HOSTS`。登记接口会校验工作区路径、运行时允许主机，并阻止同一运行时 URL 被重复绑定。OpenCode 使用 `OPENCODE_MODEL` 选择模型，并由 Compose 将 `OPENAI_API_BASE` 写入 OpenAI provider 的 `options.baseURL` 配置；密钥通过 OpenCode 容器的 `OPENAI_API_KEY` 传入。轮换密钥后需重建相应 OpenCode 服务。

多 Agent Compose 部署采用手动方式，不会由 Hermes 自动创建容器。第二个实例的服务和独立网络示例见 [docker-compose.agent2.example.yml](./deploy/docker-compose.agent2.example.yml)：

```bash
# .env 中添加：
OPENCODE_RUNTIME_HOSTS=opencode,opencode-agent-2
OPENCODE_AGENT_2_WORKSPACE_HOST_PATH=./workspaces/agent-2
OPENCODE_AGENT_2_API_KEY=<agent-2-provider-key>

docker compose -f docker-compose.yml \
  -f deploy/docker-compose.agent2.example.yml up -d
```

随后用 `workspace_path: "agent-2"` 和 `opencode_url: "http://opencode-agent-2:4096"` 绑定第二个 Agent。继续增加 Agent 时，复制示例服务，使用新的工作区、数据卷和专属网络，并把该网络加入 API 和 Worker；不要把 OpenCode 服务加入共享的默认应用网络。管理员可通过 `GET /v1/admin/agents/{agent_id}/coding-runtime` 检查运行时认证和 API 是否可达。由于使用手动部署，管理员仍需保证登记的工作区目录与 Compose 中实际挂载目录一致。

Compose 默认固定到已验证的 OpenCode `1.19.6`；升级时应显式修改 `OPENCODE_IMAGE` 并重新执行容器级验收。管理端 `GET /v1/admin/overview` 会返回接近或达到 OpenCode 并发上限的 Agent 容量告警；任务结果包含执行耗时、尝试次数，以及 OpenCode 返回的 token/cost 信息（若供应商提供）。

编程 SSE 连接 OpenCode 全局事件流并发送 `event: token` 增量，任务完成后发送 `event: result`；任务状态仍可通过任务 API 查询。管理员需要人工核对 Agent 登记的 `workspace_path` 与实际 bind mount，因为手动 Compose 无法从 API 中证明宿主机挂载来源。

创建租户需要管理员 Key：

```bash
curl -X POST http://localhost:8000/v1/admin/tenants \
  -H "Authorization: Bearer <admin-api-key>" \
  -H "Content-Type: application/json" \
  -d '{"name":"Demo","api_key":"demo-api-key-123456","concurrency_limit":100}'
```

## 验证

```bash
pytest
```

离线评估规则路由器及中英文标注集：

```bash
python scripts/evaluate_routing.py
```

评估输出准确率、混淆矩阵及分类 precision/recall；默认最低准确率门槛为 90%，可通过 `--min-accuracy` 调整。该小型固定数据集用于回归检查，不代表线上请求分布或线上误路由率。