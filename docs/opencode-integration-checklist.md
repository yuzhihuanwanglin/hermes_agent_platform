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
- [x] 编程类 SSE 请求创建持久异步任务，包含状态/进度事件、最终文本和差异结果。该 SSE 是任务进度流，不是模型 token 实时流。
- [x] 返回 OpenCode 文件变更列表和补丁；差异不可用时在结果中明确返回 warning。
- [x] 编程任务可传入受租户校验、大小受限的附件；Agent 系统提示和 Hermes 会话/长期记忆作为上下文传入，并保存完成后的对话。
- [x] 请求支持 `route=auto|assistant|coding` 显式覆盖关键词分类。

## 仍未完成 / 手动部署的限制

### P0：真实环境端到端验收

- [ ] 在 PostgreSQL 上实际执行 Alembic 迁移。
- [ ] 启动 Compose 并验证当前 OpenCode 镜像版本、Basic Auth、模型供应商和工作区写入。
- [ ] 验证真实端到端流程：创建 Agent → 手动部署专属服务 → 绑定 → 编程修改 → 读取差异 → 取消任务。
- [ ] 用两个实际运行的 Agent 容器验证互相无法访问工作区或管理服务；Compose 网络配置已静态验证，但尚无容器级隔离测试。

### P1：路由与流式能力

- [ ] 关键词分类器仍不是语义模型；需要基于真实请求集评估误路由，必要时引入可配置分类器。
- [ ] 编程 SSE 目前推送状态并在完成后给出最终答案；如需逐 token 流式输出，需要接入并关联 OpenCode event stream。
- [ ] 同一请求同时包含助理和编程子任务时，目前不会自动拆分。

### P1：手动部署运维与生产加固

- [ ] 手动 Compose 不能自动创建/删除每 Agent 运行时；管理员需维护服务定义、网络和工作区目录。
- [ ] 管理 API 可验证 URL 白名单和 API 可达性，但不能证明 operator 登记的工作区路径与容器 bind mount 一致；部署时必须人工核对。
- [ ] 增加任务执行日志关联、重试次数/耗时/成本指标和运行时容量告警。
- [ ] 细化每 Agent 模型密钥隔离与轮换；当前示例通过环境变量配置，多个实例可共用供应商密钥。
- [ ] 生产配置中固定已验证的 OpenCode 镜像版本；当前默认仍是 `latest`。

## 当前验证基线

- `pytest -q`：34 项通过；包含 OpenCode 客户端/API mock、路由、取消、SSE、附件及租户隔离测试。
- `docker compose config` 与第二 Agent overlay 静态校验通过。
- `npm --prefix web run build`：通过。
- `compileall` 与 Alembic 脚本链检查通过；迁移 head 为 `20261216_007`。
- 尚未连接真实 PostgreSQL、OpenCode 容器或模型供应商执行端到端测试；迁移尚未在 PostgreSQL 实际应用。
