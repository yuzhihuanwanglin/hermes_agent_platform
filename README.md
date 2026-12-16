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
docker compose up --build
```

API 文档：<http://localhost:8000/docs>

运营后台：

```bash
cd web
npm install
npm run dev
```

## 本地 API

```bash
cp .env.example .env
pip install -e ".[test]"
uvicorn app.main:app --reload
```

配置模型供应商：

```bash
export OPENAI_API_KEY="..."
export OPENAI_API_BASE="https://api.openai.com/v1"
```

记忆模块默认使用 `text-embedding-3-small` 生成 1536 维向量。启用向量检索和自动提取需要配置兼容 OpenAI 的聊天与 Embeddings API；容器环境已使用 pgvector PostgreSQL 镜像并在迁移中启用扩展。可通过 `EMBEDDING_MODEL`、`MEMORY_AUTO_EXTRACT`、`MEMORY_TTL_DAYS` 和 `MEMORY_MAX_LONG_TERM_ENTRIES` 调整行为。

记忆 API 支持 `GET /v1/memory?agent_id=...&q=...&offset=0&limit=50` 分页与语义检索、`GET /v1/memory/stats?agent_id=...` 统计、`DELETE /v1/memory/clear?agent_id=...&scope=session` 清理，以及 `DELETE /v1/memory/sessions/{session_id}?agent_id=...` 删除会话记忆。长期记忆过期项在访问时自动清理。

## Hermes 与 OpenCode 编程路由

普通助理请求由 Hermes 使用 Agent 配置的模型和记忆；识别为编程类的请求会交给 OpenCode，并以异步任务执行。Compose 示例包含一个 OpenCode 服务，默认映射到 `./workspaces/default`，因此只适合绑定给一个 Agent。

先在 `.env` 中设置强随机 `OPENCODE_PASSWORD`，配置 OpenCode 使用的模型供应商 API Key，并为 Agent 准备独立工作区。默认 Compose 将 `./workspaces` 以只读方式挂载到 API 的 `/workspace`，将 `./workspaces/default` 单独读写挂载到 OpenCode 的 `/workspace`。创建 Agent 后，将运行时绑定到该 Agent：

```bash
curl -X PATCH http://localhost:8000/v1/admin/agents/<agent-id>/coding-runtime \
  -H "Authorization: Bearer change-me" \
  -H "Content-Type: application/json" \
  -d '{"workspace_path":"default","opencode_url":"http://opencode:4096"}'
```

严格隔离要求**每个 Agent 使用独立 OpenCode 服务和独立工作区挂载**；不能让多个 Agent 共用同一运行时，因为代码执行工具可以访问该容器内的文件。新增 Agent 时，为它配置独有的工作区目录和 OpenCode 服务，并将该服务主机名加入 `OPENCODE_RUNTIME_HOSTS`。登记接口会校验工作区路径、运行时允许主机，并阻止同一运行时 URL 被重复绑定。OpenCode 使用 `OPENCODE_MODEL` 选择模型，容器会读取 `OPENAI_API_KEY` 和 `OPENAI_API_BASE`。

创建租户需要管理员 Key：

```bash
curl -X POST http://localhost:8000/v1/admin/tenants \
  -H "Authorization: Bearer change-me" \
  -H "Content-Type: application/json" \
  -d '{"name":"Demo","api_key":"demo-api-key-123456","concurrency_limit":100}'
```

## 验证

```bash
pytest
```