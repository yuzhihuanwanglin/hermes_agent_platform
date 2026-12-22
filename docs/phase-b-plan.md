# 阶段B（真实厂商接入与公网发布）需求唯一源与实施方案

> 本文档是阶段B需求文本的唯一来源。本文件内需求清单即正式需求基线，后续修改只在本文件追加版本记录。
>
> 需求原文由 Owner 2026-12-18 以三张图（需求清单／边界条件／验收标准）给出，第 1 节按原文收录，第 2 节是本轮对「当前平台实现状态」列的实测更正，第 5～§9 节是验收标准第 1～5 条要求的实施方案（文件路径、改动点、文件清单、实施顺序、风险），第 6 节是待业主提供的物料，第 10 节是门禁。**本件是方案唯一源；截至 12-18 17:5x，B-02／B-03 的写卷与装载已随业主点名的两轮执行完毕（见 §2 追加表），其余需求项仍为方案，实施须 Owner 批准。**
>
> 取证时间：2026-12-18 13:4x～13:5x，全部只读。同批台账见 `docs/opencode-integration-checklist.md` §15／§16。

## 0. 正式决策（Owner 2026-12-18 14:0x 三项裁定；裁定 ③ 于 14:1x 部分撤回，见 §0.1）

| 编号 | 决策 | 状态 |
| --- | --- | --- |
| ① 前端发布 | Vercel 自带 Git 集成，不采用 GitHub Actions OIDC 推送 | 已裁 PASS |
| ② 文档版本管理 | 需求唯一源必须入 Git；不取消整个 `docs/` 忽略，改设精确白名单；其它被忽略文档不自动放行；既有台账件跟踪状态保留 | 已裁 PASS |
| ③ 部署平台 | 自主管理 Linux ECS ＋ Docker Compose，不采用限制 Docker 内部网络通信的 PaaS | 形态选择有效；实例数部分见 §0.1 撤回 |
| ③ 网络拓扑 | api／worker／OpenCode 运行时同网可达；PostgreSQL、Redis 不暴露公网；运行时不需独立公网入口 | 已裁 PASS；**「运行时＝两个实例」已随 §0.1 撤回，改 `待重议`** |

### 0.1 裁定 ③ 的部分撤回（Owner 2026-12-18 14:1x）

- **撤回内容：把「双 OpenCode 实例」固定为目标架构的决定。** 依据业主原话：此前对 B-07 直接裁定 Linux ECS ＋ Docker Compose，缺少对 §9 六项未核实事项的充分审查；部署方案应以实际需求、平台能力和网络验证为依据，**不能把现状直接等同于目标架构**。
- **仍然有效的部分**：裁定 ① 前端走 Vercel Git 集成；裁定 ② 文档线精确白名单（已落 `.gitignore`）；③ 中「自主管理 ECS ＋ Docker Compose、不用限制 Docker 内部网络通信的 PaaS」这一形态选择，以及六条强制要求里与实例数无关的条目（库不暴露公网、前端经公网 HTTPS、同网可达）。
- **随之降级的本件内容**：§0 拓扑图、§5.0 的「两厂商各用一卷一实例」结论、§5.7、§5.9、§5.10 中凡以「两运行时同机常开」为前提的行，状态一律改 `待重议`，不得再被引用为目标态；实测读数保留，仅作现状证据。
- **重议时需要先定的三件事**（本件不自答）：实例数量与隔离粒度按哪条业务要求定；所选 ECS 规格与镜像对 `docker compose` 网络与挂载的实际能力；§9 **七项**未核实事项的取证结果（14:1x 时为六项，18:1x 裁定第 1 项点名新增第 7 项）。

裁定 ③ 的拓扑原文（**图中 `opencode` 与 `opencode-agent-2` 两行是当时给定的现状形状，非目标架构；实例数待 §9 取证后重议，见 §0.1**）：

```text
公网
 │
 ├── Vercel
 │     └── 前端
 │
 └── Linux ECS
       │
       └── Docker Compose 网络
             ├── api
             ├── worker
             ├── opencode
             ├── opencode-agent-2
             ├── postgres
             └── redis
```

裁定 ③ 的六条强制要求（原文收录，逐条给出落点见 §5.7）：1 API／Worker／两运行时同网可解析可访问；2 两运行时保持独立配置卷；3 PostgreSQL、Redis 不暴露公网；4 运行时不要求独立公网入口；5 不把两运行时拆到无法内网互通的独立 PaaS；6 前端经公网 HTTPS 访问后端 API。

裁定 ② 的机制事实（动手时踩到的）：Git 对被忽略目录**不再向下遍历**，故 `docs/` 这种目录级忽略行无法用 `!docs/某件.md` 反向放行。落法＝把该行改为 `docs/*` ＋ 追加 `!docs/phase-b-plan.md`，效果仍是「整目录默认忽略、只放行这一件」。已落 [`.gitignore`](../.gitignore) 第 8～9 行，读数见 §10。

### 0.2 命名分层修订（Owner 2026-12-18 14:2x，属方案修订，不构成改现役配置或代码的授权）

- 业主裁定建议（原文口径）：**停止继续扩展 `hermes` 服务商（Provider）方案**，先统一「平台层／运行时层／模型厂商层」的命名，再确定单实例还是多实例。理由是 `hermes` 作为服务商标识会让人误以为平台本身是模型厂商；三个概念分别是 Hermes Agent Platform（Agent 管理与调度平台）、OpenCode（模型请求执行运行时）、OpenAI／DashScope（实际模型厂商）。
- 本轮只登记与量化，配置卷、代码、环境变量、示例件、文档中的 `hermes` **一律未改**。

**仓内 `hermes` 的四层实况（本轮只读 grep ＋ 只读 `select` 实测；层名与两层口径的对应见 §0.3）**

| 层 | 含义 | 落点（实测） | 是否随「厂商改名」变动 |
| --- | --- | --- | --- |
| **L1 ＝ OpenCode Provider 标识（运行时层，§0.3）** | OpenCode 侧 `provider.<id>` 的键名，也是模型引用前缀 | `app/config.py:4 DEFAULT_OPENCODE_PROVIDER = "hermes"`；`app/config.py:21`／`:55`；`app/opencode.py:60`／`:62`／`:68`（错误文案点名 `OPENCODE_PROVIDER`）；`.env.example:27`；`docker-compose.yml:62`／`:116` 写 `${OPENCODE_PROVIDER:-}`（空值→回落默认）；`deploy/opencode.provider.example.json:3`；两份生产卷内 `opencode.json` 的 `provider.hermes` | **是**（本次争议对象） |
| L2 执行通道枚举（**不属任一 Provider 层**） | 平台内置对话通道 vs 走 OpenCode | `app/worker.py:21`；`app/execution.py:92`／`:272`／`:419`；`app/routes/tasks.py:333`；`tests/test_api.py:797`／`:829` | 否（同字符串不同概念，恰是歧义来源） |
| **L3 ＝ Hermes Provider 枚举（平台层，§0.3）** | 非 OpenCode 通道的厂商名 | `app/providers.py:24 _PROVIDER_BASES`＝`openai`／`qwen`／`deepseek`；`app/providers.py:29 MODEL_PROVIDER_OPTIONS`＝`platform`／`openai`／`qwen`／`deepseek`；`agents.model_provider` 列（现役库 13 行全为 `platform`） | 否（这一层早已按厂商命名，与 L1 口径不一致） |
| L4 平台自身命名（**不属任一 Provider 层**） | 库名／用户／包名／镜像／项目名／目录 | `docker-compose.yml:5-7`（`POSTGRES_DB: hermes`）、`pyproject.toml` 包名、容器名前缀、`~/.hermes-oc/` 目录 | 否（禁止连带改名） |

**业主列出的五处牵连，逐处对到实测落点（本轮 0 改动）**

| 业主关注点 | 实测落点 | 与 L1 的关系 |
| --- | --- | --- |
| 模型名称前缀 | `~/.hermes-oc/deploy.env:31 OPENCODE_MODEL=hermes/gpt-4.1`；解析见 `app/opencode.py:56`（前缀即 OpenCode Provider 标识，无前缀回落 `settings.opencode_provider`） | 前缀与 `provider` 键名必须同改，否则回落链断裂、直接 `Model unavailable` |
| OpenCode Provider 配置（运行时层） | 两卷 `/root/.config/opencode/opencode.json` 的 `provider.hermes`（键名＋`name` 字段）；仓内模板 `deploy/opencode.provider.example.json:3` | 改名对象本体；改卷需进程重启才生效 |
| Agent 默认模型 | `app/models.py:37` 默认 `gpt-4o-mini`（无前缀 ⇒ 靠 L1 即 OpenCode Provider 标识回落），现役库 13 行全为该值；即台账 N-4 的成因 | 若 L1 换成厂商名而卷内键名未同步，N-4 这类「未声明服务商」问题会以新名字复现 |
| API 地址与密钥注入 | 卷内 `provider.*.api`＋`env: ["OPENAI_API_KEY"]`；密钥走容器环境（`docker-compose.yml:153`、`deploy/docker-compose.agent2.example.yml:22`） | `api` 值与变量名不随 OpenCode Provider 的标识值变；但 `env` 能否写非 `OPENAI_API_KEY` 的名＝§9 未核实第 1 项，仍 PENDING |
| 现有模型兼容性 | 已入库的 `agents.model`（13 行无前缀）、`tasks.config_snapshot`（4 行含 `hermes` 但全是 L2） | 无前缀 ⇒ 改 L1 后所有 Agent 的解析结果**同时**改变，属一次性全局切换，需两卷先行、重启在后 |

**改名的真实波及面（量化，供后续裁定取用；本轮 0 改动）**

| 位置 | 份数（实测） | 性质 |
| --- | --- | --- |
| 代码 | 1 处常量（`app/config.py:4`） | 改默认值即可，解析逻辑（`app/opencode.py:56`）不动 |
| 仓内配置样例 | `.env.example:27` ＋ `deploy/opencode.provider.example.json` 的键名＝2 件 | 文档级件，不涉及运行时 |
| 文档 | `README.md:106` 一句「默认 `hermes`」＋本件／台账若干叙述 | 1 处规范性文字 |
| 生产配置卷 | 两卷各一份 `opencode.json` 的 `provider` 键名＋`name` 字段 | **写卷＋进程重启才生效**；**键名改名 0 次**（14:3x 那次写卷只为增 `gpt-4o-mini` 声明，`provider` 键名与 `name` 未动，见 §2 追加表） |
| 部署环境变量 | `~/.hermes-oc/deploy.env` 的 `OPENCODE_MODEL` 渲染值 `hermes/gpt-4.1`（前缀即 L1） | 1 键，改后需 api／worker 重启 |
| 历史数据 | `tasks.config_snapshot` 含 `hermes` 的 4 行 | 实测全是 L2 的 `execution_backend`，**不含厂商前缀 ⇒ 无需数据迁移** |
| 测试 | 断言 L1 的用例 0 处（全仓 `opencode_provider`／`OPENCODE_PROVIDER` 在 `tests/` 零命中）；断言 L2 的 2 处不受影响 | 改名不触发测试改动 |
| 前端 | `web/src` 内 `hermes` 命中 0 | 无耦合 |

**需要重出的既有材料**：台账 §16 那份已批未实施的拟落件 `~/.hermes-oc/opencode.json.proposed-20261218`（603 字节，sha256 前 16 位 `8695a05b…`）把 `gpt-4o-mini` 声明挂在 `provider.hermes` 之下；若 L1 改名，该件的键名需一并改，而原批准只覆盖「增加 `gpt-4o-mini` 声明」这一内容，不覆盖键名变更。


### 0.3 两层命名口径（Owner 2026-12-18 14:3x 裁定，阶段B 全部文档统一按此口径）

**裁定原文口径：两层各自命名、各自负责、不再混用。Hermes Provider 属于 Hermes Agent Platform，负责平台侧模型服务商管理；OpenCode Provider 属于 OpenCode Runtime，负责运行时模型 API 配置。两层独立维护，各自管理模型标识、API 地址和密钥。不删除任何一层 Provider 机制，不再使用「Hermes Provider」名称指代 OpenCode Provider。**

| 层名（此后唯一称呼） | 归属 | 负责什么 | 实测落点 | 生效方式 |
| --- | --- | --- | --- | --- |
| **Hermes Provider** | Hermes Agent Platform（平台层） | 平台侧模型服务商管理：厂商枚举、`agents.model_provider` 取值、平台侧 Base URL 映射与 Agent 级加密密钥 | `app/providers.py:24 _PROVIDER_BASES`（`openai`／`qwen`／`deepseek`）、`app/providers.py:29 MODEL_PROVIDER_OPTIONS`（含 `platform`）、`app/models.py:38 model_provider`（现役库 13 行全为 `platform`） | 环境变量／业务配置，走 api／worker 进程 |
| **OpenCode Provider** | OpenCode Runtime（运行时层） | 运行时模型 API 配置：`opencode.json` 的 `provider.<id>`（`api`、`models`、`env`）、模型引用的斜杠前缀、运行时容器内的厂商密钥 | `app/config.py:4 DEFAULT_OPENCODE_PROVIDER`、`app/opencode.py:56`／`:60`／`:62`／`:68`、`docker-compose.yml:62`／`:116`、`.env.example:27`、`deploy/opencode.provider.example.json:3`、两卷内 `opencode.json` | 配置卷写入＋**运行时进程重启**（§12：进程存活期不重读） |

**四条执行口径（本件与台账指针节（现 §21）一律照此）**

1. 两层的「模型标识／API 地址／密钥」各自独立：Hermes Provider 的厂商枚举与 `agents.model_provider` **不参与** OpenCode 解析链（`model_provider` 在 `app/opencode.py`／`app/execution.py`／`app/config.py` 零命中，实测），反之 `OPENCODE_PROVIDER` 也不进平台侧通道。任何一处描述都不许把两者的值或配置项互相引用。
2. 不删除任何一层机制：本轮及后续修订都不得写成「合并两层」「废弃 Hermes Provider」或「废弃 OpenCode Provider」。
3. 指代禁令：叙述 OpenCode 运行时配置时不得出现「Hermes 服务商／Hermes Provider／平台服务商」这类叫法；同理提到平台侧模型服务商管理时不得写 `OPENCODE_PROVIDER` 的值。§0.2 的 L1／L3 表只作实测清单，其层名到本节的映射＝L1→OpenCode Provider、L3→Hermes Provider；L2（`execution_backend == "hermes"`）与 L4（库名／包名／镜像名／`~/.hermes-oc/`）**两层都不是**，引用时必须写明是「同字符串的另一含义」。
4. 本裁固定的是**称呼**，不是标识值：OpenCode Provider 现用的值 `hermes` 是否换成厂商名，仍是独立待裁项（§9 待裁表标为**独立问题 A**，业主 18:0x 第 7 项已明确它不属本轮已完成事项）。因此本节不产生任何写卷、改变量、改代码的动作授权；§1／§3／§4 收录的业主需求原文按逐字原则保留（其中「OpenCode 自定义 Provider」即本节 OpenCode Provider），`README.md:106` 属阶段B 文档线之外，登记为后续同口径修订项，本轮 0 改。


### 0.4 独立问题 A／B 的落点、影响面与风险实测（12-18 18:1x 只读取证，18:1x 裁定后收录）

本节全部读数由 18:1x 的 15 支只读命令取得（grep／`psql select`／`docker exec cat`／容器内 `urllib` GET，成功 15／失败 0），**零写入**：代码、配置卷、容器、环境变量、Git、测试执行各 0 次。

**A（标识值改名）落点＝9 处，其中 5 处必须同批原子改**：① `app/config.py:4` 常量；② `~/.hermes-oc/deploy.env:33 OPENCODE_PROVIDER`；③ 同件 `:31 OPENCODE_MODEL=hermes/gpt-4.1`（前缀即 L1，解析点 `app/opencode.py:56-62`）；⑤⑥ 两卷 `provider.hermes` 的键名与 `name` 字段（写卷后必须进程重启，1.19.6 不热读）；⑦ `.env.example:27`；⑧ `deploy/opencode.provider.example.json:3`；⑨ `demo/.env.demo:11`＋`demo/up.sh:23`。影响面实测＝测试断言 L1 的 **0 处**（`tests/` 内 `hermes` 只出现在 `test_api.py` 2 行且与 provider 无关）、`web/src` **0 处**、**数据迁移 0 行**（库内 `agents.model` 带前缀 0／13 行，`tasks.config_snapshot` 含 `hermes` 的 4 行全是 `"execution_backend": "hermes"`，`opencode_provider` 键 0 行）。风险＝撞内置 id（`openai`／`alibaba*` 已占）、五处不同步触发与 N-4 同类的确定性 `Model unavailable`、必须重启有停机窗、新键名注册行为未验证（§9 未核实第 7 项）。

**B（措辞统一）落点＝实测 15 行文字、0 处触运行时**：`README.md:106` 1 行（「只写模型名时服务商取 `OPENCODE_PROVIDER`（默认 `hermes`）」指运行时层）；`.env.example:23／24／30` 3 行注释；`deploy/opencode.provider.example.json:4` 的 `name` 显示值（卷内同名字段属 A⑥）；台账含「服务商」11 行中**未归层 10 行**，分布＝前言 1／§15 2／§17 1／§18 5／§19 1（§19 属另一执行者）；本件含「服务商」9 行**已全部按两层标注＝需改 0 行**；`web/src/main.jsx` 4 行「模型服务商」经核对指平台层（Hermes Provider），用法已正确、不改。

**18:1x 裁定与执行边界**：A **暂缓**（值保留 `hermes`，与 DashScope 分离合并处理，本项转终态、不再当待裁重提）；B **只追加归层注**（历史台账不回改、§19／§20 不动），`README.md`／`.env.example` 的统一属**另次点名**，本件登记时二者仍未动一字；§5.10 的实例数与「一家一值／多厂共用一值」仍待架构选择，**A 的改名不得代裁**。本节是取证登记，不构成任何已执行的文档或配置变更。

**并行线索指针**：另一执行者 18:14 在台账新建 **§22「通用多供应商架构的现状取证与差距登记」**，收录业主「方向应当是通用多供应商架构，而不是选定供应商后再围绕它改造」的裁定与七层读数（供应商／API 接口／模型／Agent／任务路由／故障处理／Embedding），其待裁编号为 C-1～C-7。该节全文住台账，本件**不复制**其内容，只登记两点关系：① 它把本件 §5.10 的「一家一值／多厂共用一值」选项放进更大的供应商抽象里看，二者互不否决；② 其 §22.5 把独立问题 A／B 列为「挂起不动」，与本件 18:1x 裁定（A 暂缓、B 只追加）同向。若两份口径日后出现冲突，以业主裁定原文为准，不由 AI 择一。

## 1. 需求清单（Owner 原文收录）

| 编号 | 需求项 | 描述 | 前置 | 依赖 | 当前平台实现状态 |
| --- | --- | --- | --- | --- | --- |
| B-01 | 真实模型密钥接入 | DASHSCOPE_API_KEY 和 OPENAI_API_KEY 正确注入到平台配置及 Agent 2 运行环境 | 无 | 无 | 部分实现（见 §2 更正） |
| B-02 | 千问 Agent 真实模型 | 通过 OpenCode 自定义 Provider 调用千问（Qwen）模型并返回真实结果 | B-01 | B-01 | 未实现 |
| B-03 | GPT Agent 真实模型 | 通过 OpenCode 自定义 Provider 调用 OpenAI GPT 模型并返回真实结果 | B-01 | B-01 | 未实现 |
| B-04 | GitHub 仓库与分支 | 建立 GitHub 仓库，main 与功能分支推送，代码纳入版本控制 | 无 | B-01～B-03 代码完成 | 部分实现（见 §2 更正） |
| B-05 | Actions 镜像构建发布 | GitHub Actions 构建后端 Docker 镜像发布到 ghcr，前端触发 Vercel 发布 | B-04 | B-04 | 未实现 |
| B-06 | 前端部署 Vercel | web 前端部署到 Vercel，可公网访问 | B-04 | B-04 | 部分实现（见 §2 更正） |
| B-07 | 后端部署云平台 | 后端容器部署到云平台，提供公网 API 端点 | B-04, B-05 | B-05 | 未实现 |
| B-08 | 测试与 CI | 端到端联调测试，CI 运行测试，全部通过 | 无 | B-04 | 部分实现（见 §2 更正） |
| B-09 | 租户管理界面 | 后台提供租户列表／新建（密钥由管理员自填）／编辑名称与并发限额／停用／删除前依赖检查／带明确确认的删除，共六项功能 | 无 | 无（后端 4 条接口已在 `app/routes/admin.py`，缺页面入口） | 已实施（12-19 07:1x 点名落页面并跑过 52 格断言，08:0x 在真实后端上复核 39 过／1 红，08:2x 裁定通道 B 后经独立静态服务装载进现役容器、访问复测 42 过／1 红；落点见 §12.8，通道缺口与真实后端复核见 §12.9，装载见 §12.10） |

## 2. 现状列实测更正（12-18 13:4x，只读；原表四格与仓内不符）

| 编号 | 原表所写 | 实测结论 | 证据 |
| --- | --- | --- | --- |
| B-04 | 未实现：无 GitHub 仓库地址 | **已建且可达**。远端 `origin` 存在（SSH），分支 `main`＋`hermes-opencode`；本地领先 2 提交未推送 | `git remote -v`、`git ls-remote --heads origin`（返回两条 ref）、`git rev-list --count origin/hermes-opencode..HEAD`＝2、远端末次提交 `ee98bd6`（12-17 11:28） |
| B-08 | 未实现：无测试目录 | **目录与用例都在，CI 工作流也已写在版本库，但从未运行过一次**。`tests/` 8 份文件、72 个 `test_` 函数；`.github/workflows/ci.yml` 含 backend／frontend／compose-config 三个 job | `ls tests/`、`grep` 计 72 个用例、`git ls-files .github/`＝`ci.yml` 已跟踪、`git log -1 -- .github/workflows/ci.yml`＝`18c1e70`、`git branch -r --contains 18c1e70` 输出为空 ⇒ 含它的提交未推送到任何远端；`git ls-tree -r --name-only origin/hermes-opencode` 内 `.github/` 0 命中 |
| B-01 | 部分实现：`deploy/` 无最小示例件 | **已过时**。`deploy/` 现有两份示例件 | `ls -l deploy/`＝`docker-compose.agent2.example.yml`（13:22，已跟踪）＋`opencode.provider.example.json`（12:34，未跟踪） |
| B-06 | 部分实现：已构建但无 Vercel 配置 | **成立**，另补两条原表未写的硬约束（见下） | `web/dist`（`index.html`＋`assets/index-BlIWwF02.js`，构建时间 13:20）；全仓 `vercel.json` 0 命中 |
| B-02／B-03／B-05／B-07 | 未实现 | **成立**，与 §15／§16 台账读数一致 | 真实模型调用 0 次；无任何镜像构建工作流；无后端公网部署件 |

补充两条原表未覆盖、但会直接卡住 B-06／B-07 的实测事实：

1. **前端 API 地址是构建期内联**：`web/src/main.jsx:4` `const api = import.meta.env.VITE_API_URL || "http://localhost:8000";`。Vercel 侧改环境变量必须重新部署才生效（文档口径见 §5），且默认值会把公网页面指向 `localhost:8000`。
2. **后端 CORS 默认只放行本机 5173**：`app/config.py:35` `cors_allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"`。前端上公网域名后，不在 `CORS_ALLOWED_ORIGINS` 里加该域名，浏览器侧全部跨域请求会失败。
3. **工作区默认值落在仓内**：`docker-compose.yml:92`／`:158` 与 `demo/docker-compose.demo.yml:67` 的默认值分别是 `./workspaces`，与边界条件第 6 条「工作区不落仓内」相抵；现役栈因显式设 `OPENCODE_HOST_WORKSPACE_ROOT=/home/extra/hermes-oc-workspaces` 才没踩到。本仓当前盘上无 `workspaces/` 目录（实测）。

**17:5x 只读复测追加（覆盖本节前面对 §16／§5.2 的「未实施」描述——该描述只对 14:1x 那轮成立）**

| 项 | 现况实测（17:5x） | 判据来源 |
| --- | --- | --- |
| 两卷 `opencode.json`（12-19 12:1x 只读复核：已落地，两卷仍 603 字节／`8695a05b480c87a8`） | 均 603 字节、sha256 前 16 位 `8695a05b480c87a8`、`models = ['gpt-4.1','gpt-4o-mini']` | 容器内 `cat` ＋ 宿主 `python3` 解析 |
| 两运行时装载视图（12-19 12:1x 只读复核：已落地，两运行时 `/config` 各含 `gpt-4.1`／`gpt-4o-mini`） | `GET /config` 的 `provider.hermes.models` 同含两型号（重启已发生，非仅盘上落件） | api 容器内 `urllib` 带 Basic Auth 实取，两主机各 200 |
| N-3 冷启动重试（12-19 12:1x 只读复核：已落地，现役 api 进程 `opencode_cold_start_retries=2`／`_seconds=8`，宿主与两容器 `app/opencode.py` 同值 `6d2d5bce247ae030`） | 现役 api 进程内 `retries=2`／`seconds=8`；容器内 `/app/app/opencode.py` `334cffe71ccfd204` ＝ 宿主同值 | `docker exec hermes-oc-api-1 python3 -c "from app.config import settings…"` ＋ 两侧 `sha256sum` |
| 死注入（12-19 12:1x 只读复核：已落地，两运行时 `OPENCODE_CONFIG_CONTENT` 仍 absent） | 四容器 `OPENCODE_CONFIG_CONTENT` 全部 absent | 容器内逐容器取变量 |
| **仍未落地＝厂商分离** | 两卷 `provider.hermes.api` 现**同指** `https://api.openai.com/v1`，千问卷未改指 DashScope；`env` 仍只 `["OPENAI_API_KEY"]` | 同上卷内解析读数 |
| 出网（12-19 12:1x 只读复核：未修，容器内 `api.openai.com` 解析仍落 `199.59.149.244`） | 容器内 `api.openai.com` 解析仍落非 OpenAI 段（17:41 另轮已记，本轮不重复取） | 台账 §20.10 |

## 3. 边界条件（Owner 原文收录）

1. 真实密钥：`DASHSCOPE_API_KEY` 与 `OPENAI_API_KEY` 由业主提供，不得把真实密钥提交进仓库（`.env` 已在 `.gitignore` 内），CI 与部署通过 GitHub Secrets／环境变量注入。
2. Vercel：用项目 Root Directory 指向 `web/`，框架设 Vite，构建命令 `npm run build`，输出目录 `dist`。
3. ghcr：`GITHUB_TOKEN` 推 `ghcr.io/<owner>/<repo>`，镜像标签 `latest` 与 git SHA。
4. 后端部署：目标平台由业主指定（Fly.io／Render／VPS／云厂商），需公网 HTTPS 端点，`.env` 配 `CORS_ALLOWED_ORIGINS` 指向 Vercel 域名。
5. GitHub 仓库地址与 owner 由业主提供（当前工作树无 remote 时先建仓）。
6. OpenCode 配置：`opencode.json` provider 的 `api` 指向真实厂商端点，`env` 引用运行时密钥变量名，工作区不落仓内。

> 第 5 条按 §2 实测已不成立（remote 已存在），保留原文不改，状态记在第 2 节。

## 4. 验收标准（Owner 原文收录）

1. 方案须为每项需求给出具体文件路径。
2. 方案须指明每个需求的改动点（新增／修改哪些文件）。
3. 方案须列出新增或改动文件清单。
4. 方案须给出实施顺序。
5. 方案须列出风险与应对。
6. 任何 B-01～B-08 的实施在业主批准本方案后进行。
7. 需求文本只在本文件保留唯一源，下游文档只引用不复制。

## 5. 实施方案（逐需求：文件路径＋改动点）

### 5.0 先钉一条决定性结论：B-02／B-03 是配置与部署工作，不需要改代码

> 「两厂商各用一卷一实例」这一形态随 §0.1 撤回进入 `待重议`；本节其余结论（OpenCode Provider 标识由模型名前缀决定、`model_provider` 不在解析链内、两侧同读一份解析规则）来自代码实测，不受影响。

实测链：`app/execution.py:115` 取 `task.config_snapshot["opencode_base_url"]` 并要求它等于 `agent.opencode_base_url`（`:118`～`:123` 不符即报错）；现役库里两个 Agent 已分别指向 `http://opencode:4096` 与 `http://opencode-agent-2:4096`（只读 `select`）；`~/.hermes-oc/deploy.env` 的 `OPENCODE_RUNTIME_HOSTS=opencode,opencode-agent-2` 已放行两主机。而 `model_provider` 这一列在 `app/opencode.py`／`app/execution.py`／`app/config.py` **零命中**，即 OpenCode 解析链不按厂商分叉。

所以两家厂商的差异全部落在「每个运行时自己的配置卷＋自己的容器密钥」上。

> **OpenCode Provider 的 `hermes` 标识值已停止扩展（§0.2／§0.3）**：上行原写「服务商标识继续统一用 `hermes`」作废，改述为「沿用现况 L1 标识 `hermes` 只作历史记录，新方案不得再据它扩键名」；下表其余内容（各卷 `api`、`models`、密钥来源）不受影响。


| 运行时 | 配置卷 `provider.hermes.api`（**目标值**；17:5x 实测两卷现值均仍为 `https://api.openai.com/v1`） | 该卷需声明的 `models`（两卷实测已达 `['gpt-4.1','gpt-4o-mini']`） | 容器内 `OPENAI_API_KEY` 来源 |
| --- | --- | --- | --- |
| `opencode`（千问 Agent） | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus`（＋待业主定的其它千问型号） | `OPENCODE_AGENT_DEFAULT_API_KEY`＝千问 Key |
| `opencode-agent-2`（GPT Agent） | `https://api.openai.com/v1` | `gpt-4o-mini`（即 §16 已批未实施那份）＋`gpt-4.1` | `OPENCODE_AGENT_2_API_KEY`＝OpenAI Key |

未核实项（不许当已验证）：`opencode.json` 的 `env` 能否写 `DASHSCOPE_API_KEY` 这类非 `OPENAI_API_KEY` 的变量名——§12 只验过 `OPENAI_API_KEY`。故上表按「运行时内一律叫 `OPENAI_API_KEY`，值用各家 Key」设计，避开未验证路径。

### 5.1 B-01 真实模型密钥接入

| 项 | 内容 |
| --- | --- |
| 文件路径 | `~/.hermes-oc/deploy.env`（0600，仓外，现役部署环境变量唯一落点）；`.env.example`；`docker-compose.yml:149`、`deploy/docker-compose.agent2.example.yml:22`；`deploy/opencode.provider.example.json` |
| 改动点 | 修改 `~/.hermes-oc/deploy.env` 两键（现为 33 位假值，业主已裁定「假密钥不清」，本条只在**投递真 Key 那轮**动）；`.env.example` 补两行注释说明「值＝各厂商 Key，变量名在容器内固定叫 `OPENAI_API_KEY`」；`deploy/` 两份示例件按 §5.0 表格拆成千问／OpenAI 两份 provider 模板 |
| 是否写 `.env` | 否。`.env` 已被 `.gitignore` 忽略（实测 `git check-ignore .env`＝已忽略），真实 Key 只落仓外 `deploy.env` 或云平台 Secret |

### 5.2 B-02 千问 Agent 真实模型 ／ 5.3 B-03 GPT Agent 真实模型

| 项 | 内容 |
| --- | --- |
| 文件路径 | 配置卷 `hermes-oc_opencode_config`／`hermes-oc_opencode_agent_2_config` 内 `opencode.json`；持久拟落件 `~/.hermes-oc/opencode.json.proposed-20261218`（0444，603 字节，sha256 `8695a05b…`）；库内 `agents` 表两行的 `model`／`execution_backend` |
| 改动点 | ① 两卷各写一份 `opencode.json`（千问卷 `api` 指 DashScope＋声明 `qwen-plus`；GPT 卷沿用已批那份 `gpt-4o-mini`）；② 把千问 Agent 的 `model` 业务配置改为 `qwen-plus`、GPT Agent 保持 `gpt-4o-mini`；③ 生效需运行时进程重启（§12 已证进程存活期不重读配置），按业主 13:3x 裁定随**后续正常重启**，不单独重建容器 |
| 代码 | 0 改动（依据 §5.0）；**`provider` 键名（标识值 `hermes`）是否改厂商名待 §0.3／§9 裁定，未定前不得再改键名** |
| 17:5x 实施状态更正 | 本表写卷项**已执行**（另一执行者 14:3x 写入两卷、14:39～14:52 合并重建装载），见 §2 追加表与台账 §19／§20；**未完成项＝千问卷 `api` 改指 DashScope、真 Key 投递、真实厂商首轮调用** |
| 外部前置 | 真实 Key（§6）、运行时出网通道（§15：容器内 `api.openai.com` 被解析成 31.13.95.17，Verge 只听 `127.0.0.1:7897`）、公网侧改用可信 DNS |

### 5.4 B-04 GitHub 仓库与分支

| 项 | 内容 |
| --- | --- |
| 文件路径 | 版本库本身（`origin`＝SSH 远端，已存在且可达） |
| 改动点 | 提交并推送：现役 2 个未推送提交（`18c1e70`、`1931a4a`）＋工作树 16 个 `M`＋2 个未跟踪（`demo/`、`deploy/opencode.provider.example.json`）。**Git 写入由 Owner 本人执行**（全局规则 §4 永久禁止 AI 写版本库，本件不动它） |
| 已满足部分 | 仓库与 `main`／`hermes-opencode` 两分支已在远端；本地领先 2、落后 0 |

### 5.5 B-05 Actions 镜像构建发布

| 项 | 内容 |
| --- | --- |
| 文件路径 | 新增 `.github/workflows/image.yml`；改 `.github/workflows/ci.yml`（保留） |
| 改动点 | 新增工作流：`on: push` 到 `main`／`hermes-opencode` ＋ `workflow_dispatch`；`permissions: {contents: read, packages: write}`；步骤顺序 `actions/checkout@v6` → `docker/login-action@v4`（`registry: ghcr.io`、`username: ${{ github.actor }}`、`password: ${{ secrets.GITHUB_TOKEN }}`）→ `docker/setup-buildx-action@v4` → `docker/metadata-action@v6`（`type=raw,value=latest,enable={{is_default_branch}}` ＋ `type=sha`）→ `docker/build-push-action@v7`（`push: true`、`cache-from/type=gha`、`cache-to: type=gha,mode=max`、`build-args` 每行一个）。镜像名必须小写（owner／repo 含大写要转小写）。前端触发 Vercel 的部分见 §5.6，走同仓工作流或 Vercel 自带 Git 集成二选一，见 §9 待裁项第 1 项 |
| 事实依据 | 上述动作版本当前主号与 `packages: write` 的用途、`build-args` 为换行分隔列表（逗号不作分隔符）、`gha` 缓存上限每仓 10 GB 且 7 天未访问即清、`latest` 对分支需显式 `enable={{is_default_branch}}`——均经官方页核实（明细见 §11 版本记录 v1） |
| 未核实项 | GitHub 文档未给出「含空格的 `build-args` 值如何转义」的规则；本仓 `PIP_INDEX_URL` 值不含空格，暂不受影响 |

### 5.6 B-06 前端部署 Vercel（按裁定 ①＝Git 集成）

| 项 | 内容 |
| --- | --- |
| 发布方式 | Vercel 项目直连 GitHub 仓库，由 Vercel 自己的 Git 集成触发构建；**不写** `.github/workflows/vercel.yml`，不需要 `id-token: write`、`vercel/authenticate-cli-action`、`VERCEL_ORG_ID`／`VERCEL_PROJECT_ID` 三件套（原方案里那套随裁定 ① 作废） |
| 必设项 | 项目 Root Directory＝`web`（Vercel 项目设置，`vercel.json` 无此键）；框架自动检测为 Vite（构建 `vite build`、输出 `dist`），故 `buildCommand`／`outputDirectory` 不写 |
| 环境变量 | 项目环境变量 `VITE_API_URL`＝后端公网 HTTPS 地址（构建期内联进产物，见 §2 补充第 1 条）。Vercel 侧改环境变量不影响历史部署，必须重新部署才生效 |
| 配置文件 | 本阶段**不需要** `web/vercel.json`：`web/src` 内无客户端路由（`pushState`／`react-router`／`location.pathname` 全 0 命中），无深链重写需求 |
| 分支策略 | `main` → Production；`hermes-opencode` → Preview（待业主确认，见 §9 待裁第 4 项） |
| 验证判据 | ① Vercel 部署 URL 打开后页面非空白、`#root` 有节点；② 构建产物里的 API 地址串＝期望公网域名（对 `web/dist/assets/*.js` 做一次字面检索，不靠人眼看）；③ 浏览器控制台 0 error／0 跨域失败；④ 登录取数一次成功（真实 `workspace_evidence` 读数） |
| 依赖 | B-04（代码入库并推送，Vercel 才有源可拉）＋ B-07 的公网地址（否则 ②③④ 无法成立） |

### 5.7 B-07 后端部署云平台（按裁定 ③＝Linux ECS ＋ Docker Compose）
> 状态 `待重议`：本节的实例数前提随 §0.1 撤回，仅端口不暴露、HTTPS 终结、同网可达三条判据不受影响。


| 项 | 内容 |
| --- | --- |
| 文件落点 | 新增 `deploy/docker-compose.ecs.yml`（覆盖件）＋ `deploy/ecs.env.example`（非敏感部署参数样例）＋ `deploy/nginx-hermes.conf.example`（反代与 TLS 模板，仓内现无任何反代件，实测） |
| 六条强制要求的落点 | 1 同网可达：沿用 base 的 `opencode_agent_default`／`opencode_agent_2` 网络＋`OPENCODE_RUNTIME_HOSTS=opencode,opencode-agent-2`（现役 `deploy.env` 已是该值）；2 独立配置卷：`hermes-oc_opencode_config` 与 `hermes-oc_opencode_agent_2_config`（现役实测已分开，两容器各挂各的）；3 不暴露公网：ECS 覆盖件里去掉 postgres／redis 的端口发布（写法待 §9 未核实第 6 项在目标机实测后才定，现按 PENDING 处理）；4 无公网入口：两运行时只 `expose: 4096`，base 已是如此；5 不拆机：同机 Compose 单栈；6 前端走 HTTPS：反代终结 TLS，`API_BIND_IP` 保持回环，只让反代可达 |
| 必改配置 | `CORS_ALLOWED_ORIGINS` 加 Vercel 域名（`app/config.py:35` 默认只放行本机 5173）；`OPENCODE_HOST_WORKSPACE_ROOT` 指向仓外绝对路径（base 默认 `./workspaces` 与边界第 6 条相抵）；`WEBHOOK_ALLOW_PRIVATE_NETWORKS` 保持 false（默认） |
| 必填三键 | `ADMIN_API_KEY`、`OPENCODE_PASSWORD`、`POSTGRES_PASSWORD`（compose 内用 `${X:?}` 强制，缺失即起不来）；由 `python scripts/setup_env.py` 一次生成三枚 |
| 验证判据 | ① ECS 上 `docker compose ps` 六服务 Up、`api` healthy 后 `/health` 200；② 本机 `ss -ltn` 实测公网网卡上**只有** 80／443 监听，15434／6380 形态的库端口 0 命中（此项是硬判据，缺一即判 FAIL）；③ 从 ECS 之外的机器 `curl -s https://<域名>/health` 得 200；④ 容器内按服务名 `http://opencode:4096/global/health` 与 `http://opencode-agent-2:4096/global/health` 各得 401（认证挑战＝网络通、口令未给）；⑤ 前端域名出现在 `/health` 同域下的跨域预检 200 |
| 依赖 | B-05（镜像来自 ghcr，ECS 只做 `pull` ＋ `up`）、B-01 密钥、B-04 推送；**实例数前提待 §9 七项取证后重议**（原六项＋18:1x 裁定新增的第 7 项） |

### 5.8 B-08 测试与 CI

| 项 | 内容 |
| --- | --- |
| 文件路径 | 已有 `tests/`（8 份／72 用例）、`.github/workflows/ci.yml`（backend／frontend／compose-config 三 job）、`scripts/evaluate_routing.py`；新增 `tests/test_phase_b_e2e.py`（端到端联调，属**测试代码**，须业主逐次点名才写） |
| 改动点 | ① 现有 CI 从未运行过，第一手动作就是把 `18c1e70` 之后的提交推上去（业主执行），再读 Actions 结果；② 端到端测试需真实 Key ＋ §5.2 的出网通道；③ 本机 `gh` 令牌失效（`gh auth status`＝authentication failed），取远端读数需业主重新登录或给可读的令牌 |
| 门禁口径 | 单元测试与集成测试的**编写与执行**都需业主逐次授权（全局规范 §五.4 第 6 条），本件只列不写 |

### 5.9 任务拆分与依赖映射（子任务级，含容器归属与验证判据）
> 状态 `冻结`：本表与 §5.10 于 14:0x 追加，业主 14:1x 裁定「当前不需要新增任务拆解」，故本表不再扩展；其中 B-02／B-03 各行的双实例前提随 §0.1 降级为 `待重议`，其余行只作候选动作与判据记录，不构成批准。
>
> **双实例前提影响的行（逐行核对本表 25 行所得，14:1x）**：直接依赖「两运行时常开」的 12 行＝B-01-a、B-01-b、B-01-c、B-02-a、B-02-c、B-02-d、B-03-a、B-03-c、B-03-d、B-07-b、B-07-c、B-08-b；间接 3 行＝B-02-b、B-03-b、B-05-c（业务配置与镜像引用本身成立，但判据里的主机名／服务形状随实例数变）；与实例数无关 10 行＝B-04-a、B-04-b、B-05-a、B-05-b、B-06-a、B-06-b、B-06-c、B-07-a、B-08-a、B-08-c。合计 12＋3＋10＝25 行，与本表行数回读一致。


容器归属列的含义：该动作的落点在哪个实体上。`宿主`＝版本库所在机器文件系统；`运行时A`＝`hermes-oc-opencode-1`；`运行时B`＝`hermes-oc-opencode-agent-2-1`；`平台`＝`api`／`worker` 两容器共用同一镜像与同一份解析规则。

| 子任务 | 动作 | 文件落点 | 容器归属 | 验证判据（可反证） | 前置 |
| --- | --- | --- | --- | --- | --- |
| B-01-a（12-19 12:1x 复测：未执行，运行时A 内 `OPENAI_API_KEY` 长度仍 33＝假值） | 千问 Key 注入部署环境 | `~/.hermes-oc/deploy.env` → ECS 侧等价件 | 宿主（喂给运行时A） | 运行时A 内 `OPENAI_API_KEY` 长度＝预期且**不等于** 33（现役假值长度） | 业主给 Key |
| B-01-b（12-19 12:1x 复测：未执行，运行时B 内同 33 位假值，仓外 `deploy.env` 该项长度亦 33） | OpenAI Key 注入部署环境 | 同上 | 宿主（喂给运行时B） | 运行时B 内同判据；两容器值互不相同（只比长度与前后缀指纹） | 业主给 Key |
| B-01-c（12-19 12:1x 复测：未完成，`deploy/` 只有 `opencode.provider.example.json`，千问第二份件不存在） | 两份 OpenCode Provider 模板拆分并入库 | `deploy/opencode.provider.example.json`、新增 `deploy/opencode.provider.qwen.example.json` | 无（版本库件） | 两份件的 `api` 各自指向 DashScope／`api.openai.com`，`models` 各含目标型号；`git status` 中不再是 `??` | B-04-a |
| B-02-a（**已完成**：14:3x 已写，`models` 增 `gpt-4o-mini`；`api` 未指 DashScope＝未完成部分） | 写运行时A 配置卷 | 卷 `hermes-oc_opencode_config` 内 `/root/.config/opencode/opencode.json` | 运行时A | 卷内文件 sha 变、`models` 含 `qwen-plus`；写前落仓外 0444 改前副本 | B-01-a |
| B-02-b（12-19 12:1x 只读实读：未执行，绑 `http://opencode:4096` 的 Agent 现值 `gpt-4o-mini`，非 `qwen-plus`） | Agent 1 模型业务配置 | 库内 `agents.model` | postgres | `select model from agents where opencode_base_url like '%opencode:4096'` 返回 `qwen-plus` | 无 |
| B-02-c（**已完成**：14:52 合并重建后 `/config` 实测含两型号） | 生效（进程重读） | — | 运行时A | 重启后 `GET /config` 的 `hermes.models` 含 `qwen-plus`（**重启前必须仍为旧值**，否则判据恒真） | B-02-a |
| B-02-d（**未执行**：真 Key 未投递＋容器出网仍被 DNS 污染，两道前置） | 真实调用一轮 | 任务接口 | 运行时A＋平台 | 任务终态 `succeeded`、回复非空、`/config` 视图显示走 `hermes`、宿主侧厂商请求日志命中 1 次 | B-02-c |
| B-03-a（**已完成**：卷内哈希＝拟落件哈希 `8695a05b…`，实测 `models = ['gpt-4.1','gpt-4o-mini']`） | 写运行时B 配置卷 | 卷 `hermes-oc_opencode_agent_2_config`，内容＝`~/.hermes-oc/opencode.json.proposed-20261218`（0444，sha256 `8695a05b…`） | 运行时B | 卷内哈希＝拟落件哈希；`models` 由 `['gpt-4.1']` 变 `['gpt-4.1','gpt-4o-mini']` | B-01-b |
| B-03-b（12-19 12:1x 只读实读：已完成，绑 `http://opencode-agent-2:4096` 的 Agent 现值即 `gpt-4o-mini`） | Agent 2 模型业务配置 | 库内 `agents.model`（现值 `gpt-4o-mini`） | postgres | 保持 `gpt-4o-mini`，无需改；改判据为「卷内已声明即可用」 | B-03-a |
| B-03-c（**已完成**：同 B-02-c 读数） | 生效 | — | 运行时B | 同 B-02-c 形状，目标值换 `gpt-4o-mini` | B-03-a |
| B-03-d（**未执行**：同 B-02-d） | 真实调用一轮 | 任务接口，`route` 传 `coding`（`app/routes/tasks.py:81`／`:333`，前端无此入口） | 运行时B＋平台 | 终态 `succeeded`＋非空回复＋非空 diff 文件清单 | B-03-c |
| B-04-a（12-19 12:1x 复测：已完成，业主已提交至 `85ce44b`；AI 侧版本库写入 0 次） | 提交本轮改动（18 项） | 版本库 | 无 | `git status --porcelain` 干净；**由业主执行**（AI 侧 Git 写入 0 次） | 无 |
| B-04-b（12-19 12:1x 复测：未完成，远端 `hermes-opencode` 停在 `d75e8e1`，本地领先 3 提交未推送） | 推送 `hermes-opencode`（含 2 个未推送提交） | `origin`（SSH） | 无 | `git ls-remote --heads origin` 的该分支 SHA＝本地 HEAD | B-04-a |
| B-05-a（12-19 12:1x 复测：已完成，`.github/workflows/image.yml` 已入库） | 新增镜像构建发布工作流 | `.github/workflows/image.yml` | 无（Actions  runner） | 工作流文件通过 `actionlint` 或至少 `yamllint`；`permissions` 含 `packages: write` | B-04-b |
| B-05-b（12-19 12:1x 复测：已首跑，`sha-d75e8e1` 于 08:1x～08:4x 曾公开可读；本轮匿名 `tags/list` 回 401＝现况读数不可得） | 首跑取镜像 | ghcr | 无 | ghcr 上出现 git SHA 标签且指向当前提交；`latest` 只在默认分支出现 | B-05-a |
| B-05-c（12-19 12:1x 复测：未执行，目标机未定＝§6 第 4 行待业主） | ECS 侧引用镜像 | `deploy/docker-compose.ecs.yml` | api／worker | ECS `docker compose pull` 后 `image` ID 与 ghcr 一致 | B-05-b |
| B-06-a（暂缓：业主 12-19 08:2x 裁前端装载走通道 B＝独立静态服务、公网不开放，Vercel 关联未做） | Vercel 项目关联仓库 | Vercel 控制台（仓外） | 无 | 项目 Git 集成页显示 `hermes-opencode`／`main` 两分支 | 业主授权建仓关联 |
| B-06-b（暂缓：同上，`VITE_API_URL` 未设生产值） | Root Directory 与环境变量 | Vercel 项目设置 | 无 | 构建日志出现 `vite build` 且产物目录 `dist`；`VITE_API_URL` 已设生产 | B-06-a、B-07-c |
| B-06-c（暂缓：等价验证由 §11 v34 轮的独立静态服务交付，公网发布未执行） | 首发布与判据 | 同上 | 无 | §5.6 四条判据齐（含产物内 API 地址字面检索命中） | B-06-b |
| B-07-a（未开始：机器、域名与 TLS 待业主，见 §6 第 4 行） | ECS 机器、域名与 TLS | ECS 宿主 | 无 | 证书链有效、到期时间已登记 | 业主提供机器 |
| B-07-b（未验证：`deploy/docker-compose.ecs.yml` 已在库，但未在目标机实测＝§9 第 6 项仍记 PENDING） | 写 ECS 覆盖件 | `deploy/docker-compose.ecs.yml` | postgres／redis（去发布端口） | `docker compose -f … config` 渲染结果内 postgres／redis 无 `published` 字段 | B-07-a |
| B-07-c（未执行：无目标机） | 首次起栈 | ECS 宿主 | 六容器 | §5.7 五条判据齐，其中 `ss -ltn` 公网侧库端口 0 命中为硬闸 | B-07-b、B-05-c |
| B-08-a | CI 首跑读数 | `.github/workflows/ci.yml`（已在库，未推送） | 无 | Actions 三个 job 全绿；任一红则本步 FAIL | B-04-b |
| B-08-b（已实现（工作树）：`tests/test_phase_b_e2e.py` 561 行三枚节点，点名跑 2 过／1 跳／0 红；真实厂商线缺省跳过＝未验证） | 端到端联调测试 | 新增 `tests/test_phase_b_e2e.py`（测试代码，**需业主点名**） | 平台＋两运行时 | 用例覆盖两条真实链，且反证＝断掉 Key 时该用例必红 | B-08-a、B-02-d、B-03-d |
| B-08-c（已执行：最新全套入账 231 过／3 跳／0 红＝12-19 12:01，见 `docs/model-marketplace-plan.md` §16；本轮 0 次重跑） | 全量测试与门禁执行 | `pyproject.toml`（`testpaths = ["tests"]`） | 无 | 执行记录＋通过数（现存量：12-18 14:1x 全量 **94 过／0 红**，出处＝台账 §18 末段；此前 92 过／2 红的两红已由业主点名改断言消除） | 业主点名 |

依赖链主序：`B-01-a/b → B-02-a/B-03-a → （重启）→ B-02-d/B-03-d → B-04-a → B-04-b → {B-05-a, B-08-a}`；`B-07-a → B-07-b → B-07-c → B-06-b → B-06-c`；两条链在 `B-07-c 的公网 HTTPS 地址` 处汇合后才可做 `B-08-b`。

### 5.10 配置项落点主表（键｜管什么｜现况｜归属｜生效方式｜判据）
> 状态 `冻结`：同上。表内「现况」列是本轮只读实测值，可作现状证据；「生效方式」列引用的机制中，Compose 合并语义已于 14:1x 完成文档核实，见 §11 v2 行。


| 配置键 | 管什么 | 现况（只报键名／长度／形态） | 归属容器 | 生效方式 | 验证判据 |
| --- | --- | --- | --- | --- | --- |
| `ADMIN_API_KEY` | 平台管理接口鉴权 | 已设（compose 强制非空） | api／worker | 环境变量（重启） | 无 Key 调 `POST /v1/admin/tenants` 得 401，带 Key 得 201 |
| `OPENCODE_PASSWORD` | 运行时 Basic Auth | 已设；12-18 曾进过一次输出，业主裁定**不轮换** | 两运行时＋api／worker | 环境变量（重建容器） | api 容器内按名访问两运行时 `/global/health` 均 401 |
| `POSTGRES_PASSWORD` | 库口令 | 已设 | postgres／api／worker／migrate | 环境变量 | `pg_isready` healthy＋migrate 退出码 0 |
| `MODEL_CREDENTIAL_ENCRYPTION_KEY` | Agent 级密钥的 Fernet 加密 | 已设 | api／worker | 环境变量 | 存一次 Agent 密钥后能读回 `model_api_key_configured` 布尔（不回明文） |
| `OPENAI_API_BASE`／`OPENAI_API_KEY` | Hermes 助理侧模型通道 | 已设 | api／worker | 环境变量 | 非 OpenCode 通道一次对话成功 |
| `OPENCODE_AGENT_DEFAULT_API_KEY` | 运行时A 的厂商 Key | **33 位假值**（前缀 `fake-vali`），业主裁定暂不清 | 运行时A（容器内叫 `OPENAI_API_KEY`） | 环境变量（重建容器） | 容器内长度≠33 且与 B-01-b 值不同 |
| `OPENCODE_AGENT_2_API_KEY` | 运行时B 的厂商 Key | 同上 33 位假值 | 运行时B | 环境变量（重建容器） | 同上 |
| `OPENCODE_MODEL`／`OPENCODE_PROVIDER` | OpenCode Provider 标识与回落模型（运行时层） | 渲染值 `hermes/gpt-4.1`＋`hermes` | api／worker | 环境变量 | 容器内跑解析脚本，四场景两侧逐字符一致（§15 已过） |
| `OPENCODE_RUNTIME_HOSTS` | 运行时主机允许清单（SSRF 闸） | `opencode,opencode-agent-2` | api／worker | 环境变量 | 允许清单外的 URL 建 Agent 被拒；清单内 201 |
| `OPENCODE_HOST_WORKSPACE_ROOT` | 工作区宿主目录 | 现役指仓外绝对路径；base 默认 `./workspaces`（相抵边界第 6 条） | api（只读）＋两运行时（读写） | 挂载 | 渲染件内该挂载源为仓外绝对路径；仓内无 `workspaces/` 目录 |
| `CORS_ALLOWED_ORIGINS` | 跨域放行 | 默认仅本机 5173 | api | 环境变量 | 带 Vercel 域名的预检 200，未放行的域名被拒 |
| `WEBHOOK_ALLOW_PRIVATE_NETWORKS` | 回调出网私网闸 | false（默认，保持） | worker | **环境变量在本栈当前无效**：12-19 05:1x 实测三份 compose 件（base／agent2 覆盖／ecs）对该键 **0 个 `${...}` 转发位**，渲染件内也无该键，容器取的是 `app/config.py:50` 的代码默认 false；要改须先给 compose 加转发位 | 指向内网地址的回调被拒（README:128 所述两层检查） |
| `OPENCODE_TURN_TIMEOUT_SECONDS` | 单轮墙钟预算（N-1 修复依赖） | 同上 | api／worker | 同 `WEBHOOK_ALLOW_PRIVATE_NETWORKS`：三份 compose 件 **0 转发位**，现役取 `app/config.py:28` 代码默认 240；与已转发的 `OPENCODE_TIMEOUT_SECONDS`（compose `:68,128`，默认 270）是**两个键**，勿混 | 容器内 `Settings().opencode_turn_timeout_seconds` 读数＝期望值（改前需先补转发位） |
| `opencode.json` → `provider.hermes.api` | 厂商端点 | 现值**两卷同为** `https://api.openai.com/v1`（千问卷待改指 DashScope） | 对应运行时 | 配置卷＋**进程重启**（§12：进程存活期不重读） | 运行时 `GET /config` 的 `hermes.api` 为新值 |
| `opencode.json` → `provider.hermes.models` | 可用型号声明 | 17:5x 实测**两卷均已** `['gpt-4.1','gpt-4o-mini']`（装载视图同值） | 对应运行时 | 配置卷＋进程重启 | `GET /config` 的 `hermes.models` 含目标型号，且未声明型号仍报 `Model unavailable`（反证） |
| `VITE_API_URL` | 前端 API 地址 | 仅本地 vite 临时设过，已关闭 | 无（构建期） | Vercel 项目环境变量＋**重新部署** | 部署产物 JS 内字面检索到该地址串 |


**双实例前提影响的配置键（逐行核对本表 15 键所得，14:1x）**：随实例数变的 7 项＝`OPENCODE_PASSWORD`（归属两运行时）、`OPENCODE_AGENT_DEFAULT_API_KEY`、`OPENCODE_AGENT_2_API_KEY`、`OPENCODE_RUNTIME_HOSTS`（现值含两主机名）、`OPENCODE_HOST_WORKSPACE_ROOT`（读写挂载份数）、`opencode.json → provider.hermes.api`、`opencode.json → provider.hermes.models`；与实例数无关的 8 项＝`ADMIN_API_KEY`、`POSTGRES_PASSWORD`、`MODEL_CREDENTIAL_ENCRYPTION_KEY`、`OPENAI_API_BASE`／`OPENAI_API_KEY`、`OPENCODE_MODEL`／`OPENCODE_PROVIDER`、`CORS_ALLOWED_ORIGINS`、`WEBHOOK_ALLOW_PRIVATE_NETWORKS`、`VITE_API_URL`。 另有第三重依赖：本表 `opencode.json → provider.hermes.*` 两行与 `OPENCODE_PROVIDER` 一行的**键名本身**待 §0.2 命名裁定，实例数定了也还不能落笔。
**「归属容器」列以「两运行时」为现况描述，实例数随 §0.1 撤回进入待重议。三种候选口径的落点差异如下（全部为候选、非裁定，本轮 0 实施；本表于 14:0x 首次落盘，此前不存在）**

> 相关并行线索＝台账 §22（另一执行者 18:1x 的通用多供应商架构取证，待裁 C-1～C-7），本件只指路不搬正文，见 §0.4 末段。
> 业主 12-18 18:1x 裁定第 3 项曾记 **§5.10 仍待架构选择**（当时逐字收录见 §11 v9 行）；**业主 12-19 指令已撤除该待裁状态**＝分层架构与实施分工已定，本侧平台层／另一执行者运行时层，两层 Provider 各自保留。因此下表三行**转为归档候选（非本侧待决）**，本件不得再就实例数或「一家一值／多厂共用一值」向业主提问；运行时侧粒度的现行裁定＝台账 §23.1（C-8）。
> 业主 12-18 18:1x 裁定第 3 项补充裁定：**§5.10 仍待架构选择**——「一家厂商一个 OpenCode Provider」与「多个厂商共用一个 OpenCode Provider」**不由独立问题 A 的改名问题代替裁定**。因此本表的三选项保持候选，A 的暂缓不放行也不否决其中任何一项。

| 候选口径 | 配置与交付落点差异 | 平台侧代码改动 | 验收判据差异 | 取证前置 |
| --- | --- | --- | --- | --- |
| ① 单实例双厂商 | 一份 `opencode.json` 声明两个 `provider` 条目（＝两个 OpenCode Provider）；容器仍 1 个，但**容器级环境变量只能承载一把厂商 Key**，第二把的注入位置未定 | 0 行（服务商身份仍由模型名前缀决定，`app/opencode.py:56`；回落服务商只有一个，故第二厂商靠业务配置切换） | 判据改为「同一运行时内两服务商各自 `api` 正确」，并需新增「Agent1 用 A 厂商、Agent2 用 B 厂商」的同实例交替用例 | §9 未核实第 1 项（`opencode.json` 的 `env` 是否接受 `OPENAI_API_KEY` 以外的变量名）——不通则本口径不成立 |
| ② 同镜像多实例（＝现况形状，仅作候选） | 每个实例各一段 service ＋ 各自配置卷 ＋ 各自注入点；`OPENCODE_RUNTIME_HOSTS` 列全部主机名（`app/config.py:34`） | 0 行（运行时选择键是 `agents.opencode_base_url`，`app/models.py:45`；快照进任务见 `app/execution.py:116`／`:120`／`:178`） | 各实例 `GET /config` 的 `hermes.api` 独立可读；两 Agent 各出一次真实回复；运行时端口未对宿主发布 | 无新增（本形状的配置卷、网络、渲染值本轮已只读实测） |
| ③ 两实例跨机／跨部署 | 运行时不属本栈：base 的 `depends_on` 与实际服务定义不可复用，需独立部署件；允许清单要含外部主机名或地址，触及 SSRF 闸与私网闸（`app/config.py:34`／`:46`），需 TLS ＋ Basic Auth ＋防火墙白名单 | 0 行解析代码；改的是部署件与允许清单配置，不是环境变量名 | 判据从「容器内按服务名可达」换成「跨机经加密入口可达且公网侧无裸端口」 | 边界第 4 条的部署位置由业主指定 ＋ §9 七项网络与平台取证 |

三行共同的已实测前提：**平台侧解析规则与实例数无关**，故任一口径都不需要改解析代码；差异全在部署件、配置卷数量与出网／鉴权判据。

### 5.11 平台层通用多供应商架构（业主 12-18 18:2x 指令「没有就实现」＋分层开工前五项；**工作树已落地，未进现役、未经真实厂商验证**）

> 业主指令原文收录：第 1＋4 层＝厂商清单改为数据（标识／地址／密钥引用／协议形状／能力声明）＋Agent 地址来自供应商记录；第 2 层＝Provider Adapter 抽象（接口＋注册表＋按协议分派），各家型号知识不再写死；第 3 层＝模型标识统一（供应商/型号 单串＋目录供应商维度）；第 5 层＝路由层加供应商／型号维度；第 6 层＝备用模型与供应商切换机制。**运行时层（C-8 OpenCode Provider 粒度）不由本侧代裁、不在本轮实施。**
> 与本件 §0.3 两层命名的关系：本节点全部落在 **Hermes Provider（平台层）**，未写任何配置卷、未改 OpenCode Provider 键名、未触碰标识值 `hermes`。
> **本表「状态」列的口径（业主 12-19 指令）**：只描述 `app/`＋`migrations/` **工作树**内的实现与本机替身取证，**不含**现役容器装载、**不含**真实厂商调用、**不含**仓内测试通过。五档状态的完整分离口径见 §10.2。

| 层 | 落点（文件:行按 18:4x 工作树） | 判据（本轮实测命中项） | 状态（＝工作树，见 §10.2） |
| --- | --- | --- | --- |
| 1＋4 多家地址与多家密钥 | `app/models.py:62`（`model_providers` 表：标识／地址／密钥引用／协议／能力／型号表／默认型号／备选序／运行时引用／开关）；`app/providers.py:434-476`（`resolve_provider`／`list_providers`／内置四枚首读补种）；`app/routes/providers.py`（管理端 CRUD 全套守卫） | 免改代码新增厂商即可见；重复建 409／非 http(s) 422／未注册协议 422／自指与幽灵备选 422／内置件只禁不删 409／被引用删 409（点名占用数）；Agent 表无地址列 | **工作树已落地＋本机替身验证**（能力声明字段可存可读，但 `app/` 内无判据消费它） |
| 2 Provider Adapter 抽象 | `app/providers.py:83-109`（`WireAdapter` 注册表＋`adapter_for`）、`:358`（仓内唯一真实适配器＝`openai-chat-completions`）、`:484-489`（取凭证期即校验协议有无适配器）；型号知识随行：`supports_reasoning_effort()`／`parameters_for_attempt()`（`:600+`） | 第二协议经临时注册即被分派（未落仓）；未注册协议在**建 provider 时**与**取凭证时**各红一次；`reasoning_effort` 按厂商行的 `reasoning_model_pattern` 决定发与不发，`app/model_tiers.py` 内不再有按厂商写死的型号表 | **部分实现**：接口／注册表／分派三件齐，但**仓内只注册一种协议适配器**（`app/providers.py:19,365`＝`openai-chat-completions`），第二协议只在探针进程内注册 ⇒ 非 OpenAI 兼容厂商现状仍接不上，**不得计入完成项** |
| 3 模型标识统一 | `app/model_ref.py`（`<provider>/<model>[#<variant>]` 解析与组合）；`app/models.py`（`Agent.model_ref` 属性，行内仍分列存）；`app/providers.py`（`model_catalog_refs` 由厂商行派生聊天目录，`DEFAULT_PLATFORM_MODEL` 为内置 `platform` 行的型号声明）；`app/config.py`（只留 `ENFORCE_MODEL_CATALOG` 开关，`AVAILABLE_MODELS` 已随 12-19 目录派生改造删除）；`app/routes/models.py`（目录出 `provider`／`model_ref`／`status`）；`app/schemas.py:87`（`AgentOut.model_ref`） | 单串双向可逆、裸名回落 Agent 自有厂商、`a/b/c` 与未知厂商各 422；目录无密钥的厂商记 `not_configured` 而非隐身；命名空间隔离＝业务前缀永不成 `providerID`（`app/opencode.py:_model_reference` 经 `runtime_provider_ref` 换算） | **工作树已落地并验证**；`ENFORCE_MODEL_CATALOG` 在 `~/.hermes-oc/deploy.env` 已置 `true`（12-19 03:2x 开闸轮），但现役 api／worker 仍是改前镜像 ⇒ **目录派生代码未装载**，改动随下一次带 `--build` 的重建生效；`runtime_provider_ref` 在平台侧只存不用，其运行时消费归第 4 档 |
| 5 路由层加供应商／型号维度 | `app/routing.py:41-88`（`model_routes` 装载校验）、`app/routes/tasks.py:_model_selection`（入队与流式两条路径定路由并写快照 `model_provider`／`model`／`model_tier`／`model_route`） | 命中规则覆盖 Agent 自身选择、显式请求档位仍高于规则档位、规则指向不可用厂商时**请求直接红**而非静默回落；快照内不含编译后的正则 | **部分实现**：厂商／型号／推理档三维已落规则与快照；**成本与延迟两维 0 实现**（12-19 复核 `grep -rn "latency\|cost_usd\|pricing\|price" app/ --include=*.py` 无命中，与台账 §22.2 第 5 层差距同判） |
| 6 备用模型与供应商切换 | `app/providers.py:573-609`（`attempt_chain`＝行内 `fallback_providers` 序＋型号重映射）、`:611-641`（`AttemptLedger`）、`:688+`（失败即切、审计事件 `model_provider_failover`）；`app/execution.py`（结果带 `provider_attempts`） | 第一厂商 HTTP 500 后真换厂商拨号且型号重映射；用量与 `provider` 归实际应答方；无型号映射／无密钥／已停用的备选记 `skipped` 且**零拨号**；密钥不跨厂商重放（L5 实测）；流式已出正文后拒绝切换 | **工作树已落地并验证（含 N-5 修复）**；真实厂商链上的切换未验证；`provider_attempts` 只在成功结果内，跨任务的成本／计费归因统计面未建 |

**本轮取证（全部为 `/tmp` 一次性脚本，非仓内测试，未跑 pytest）**：`/tmp/mvp_check.py` 44／44、`/tmp/mvp_api.py` 42／42、`/tmp/mvp_e2e.py` 32／32，合计 118 项。e2e 五段＝L1 无规则命中由 Agent 自有厂商应答、L2 规则选 `va`→500→切 `vb` 且 `m1`→`m2` 重映射、L3 单串标识在 Agent 记录上往返、L4 链绕回 Agent 自有厂商时花**该 Agent 自己的密钥**（该厂商无管理密钥，只有此路可通）、L5 他厂密钥不外溢且无密钥备选不拨号。出站全部指向 `127.0.0.1` 替身端口且 `OPENAI_API_BASE` 同改本地 ⇒ 真实厂商 0 次触网。**12-19 01:5x 补一次仓内全套**：`.venv/bin/python -m pytest tests -q` ＝ **95 过／0 红／退出码 0**（1.85 s，节点分解 26＋25＋17＋13＋7＋6＋1＝95，详见 §10.2 第 2 档与台账 §21.9）。但该绿值只证**旧契约未回归**：`fallback`／`provider_attempts`／`attempt_chain`／`model_routes`／`runtime_provider_ref`／`ModelProvider` 在 `tests/` 内均 **0 命中**，本轮新落的第 1／5／6 层与两层桥接**无仓内用例**，那几块的证据仍只有上述 `/tmp` 一次性探针。

**新登记缺陷 N-5（本轮发现并已修，取证详情见台账 §21.6）**：降级链把已解密的明文主密钥当 Fernet 密文传入取凭证函数，凡「备选厂商＝Agent 自有厂商」必然 `CredentialEncryptionError`；同源第二处＝Agent 自己的密文从未随凭证下传，绕回自有厂商时无密钥可取。反证已机读留档（改前红／改后绿，同一脚本）。

**本侧另一处回归（同轮已修，登记在台账 §21.7）**：第 3 层改造时把可能为空的业务模型直接喂给必须非空的解析器，使 `app/opencode.py` 注释自述的「空业务模型回落 `OPENCODE_MODEL` 型号段」永不可达（即另一执行者 §23.8 第 1 组 12 红的根因）。修法＝空值不进解析器，非空值仍校验、非法写法照旧红。

**本节点未做的事（不属已落地）**：管理接口的后台前端页面（现只有 HTTP 面）；第二协议适配器的仓内实现；跨任务成本与延迟查询面（原列「`ENFORCE_MODEL_CATALOG` 开闸」一项已按事实移出：现役已为 true，但那是**配置偏离**而非本侧已落地的既定配置，见 §9 收口登记行）；真实厂商 Token 投递后的首轮业务调用。

#### 5.11.1 五层 ↔ 业主七项平台能力的对应关系（业主 12-19 指令新增，替代「五层全部落地」的旧表述）

业主 12-18 18:1x 的七层目标口径（逐层读数已登记在台账 §22.1／§22.2）＝**供应商层／API 接口层／模型层／Agent 层／任务路由层／故障处理层／Embedding 层**。本轮开工令的「第 1＋4／2／3／5／6 层」＝五项指令条目，覆盖七层中的**六层**（第 1＋4 项一次覆盖供应商层与 Agent 层），第 7 层 Embedding 不在本侧射程。逐层状态：

| 业主七项平台能力（§22.1 口径） | 本轮指令项 | 工作树落点（12-19 当轮复核） | 状态（严格按 §10.2 五分，未实现／未验证不计入完成） |
| --- | --- | --- | --- |
| 1 供应商层＝厂商清单改为数据 | 第 1＋4 项 | `app/models.py:70-85`（`model_providers` 表 12 列）＋迁移 `migrations/versions/20261218_012_model_provider_registry.py`＋`app/routes/providers.py` CRUD | **已实现（工作树＋现役）**：12-19 04:35 合并重建已装载（api `66b83c82fc58`／worker `138d4648dbaf`，台账 §21.11）；真实厂商仍未验证 |
| 4 Agent 层＝Agent 地址来自供应商记录 | 第 1＋4 项 | `app/models.py:39-43` 无地址列；`app/providers.py:481-530` 地址与协议一律取自厂商行 | **已实现（工作树）** |
| 2 API 接口层＝Provider Adapter 抽象 | 第 2 项 | 接口＋注册表＋按协议分派（`app/providers.py:95-121`，闸门与分派成对出现在 `:1000-1001,1021-1022,1042-1043`）＋写入侧两处协议校验（`app/routes/providers.py:121-125,168-175`）＋协议清单接口（`app/routes/providers.py:97-100`）；**12-19 05:1x 第二协议适配器 `anthropic-messages` 已落工作树**（`app/providers.py:22,416-651`，注册在 `:653`） | **已实现（工作树，现役未装载）**：两种协议在册（`openai-chat-completions`／`anthropic-messages`），非 OpenAI 兼容厂商可接；**仓内用例只打回环替身，Messages 协议未按真实厂商拨过** ⇒ 接线侧仍记未验证（§10.1 第 2／3 档）。本行原状态「部分实现／第二协议适配器 0 落仓」是 12-19 04:5x 的读数，已按 §11 v21 行改写 |
| 3 模型层＝标识统一＋目录厂商维度 | 第 3 项 | `app/model_ref.py`＋`Agent.model_ref`＋目录带 `provider`／`model_ref`／`status` | **已实现（工作树）**；仓内默认关（`app/config.py:48`＝False、`docker-compose.yml:84,140` 缺省 `false`、`.env.example:72`＝false），**但现役实际为 true＝配置偏离**（来源＝仓外 `~/.hermes-oc/deploy.env:10`，业主 12-19 04:5x 收口第 7 项登记，见 §9 与本件 §11 v17 行） |
| 5 任务路由层＝加供应商／型号维度 | 第 5 项 | `app/routing.py:41`（`MODEL_ROUTE_KEYS`＝name／pattern／provider／model／tier）＋快照落四键 | **部分实现**：三维已落；**成本与延迟两维 0 实现**（12-19 `grep -rn "latency\|cost_usd\|pricing\|price" app/ --include=*.py` 无命中） |
| 6 故障处理层＝备用模型与供应商切换 | 第 6 项 | `attempt_chain`＋`AttemptLedger`＋`model_provider_failover` 审计＋N-5 修复 | **已实现（工作树）**；真实厂商链上切换未验证 |
| 7 Embedding 层＝独立于对话厂商 | **不在本轮本侧五项内** | 由另一执行者按待裁 C-7 落地（台账 §23），本侧未复测、不代证 | **不属本侧射程** |

两点必须与上表同读，不得省略：

1. **「能力声明」自 12-19 05:1x 起是行为，不再是纯字段**：`capabilities` 与 `reasoning_model_pattern` 都能存能读（`app/routes/providers.py:46,136-138,186-187`），消费点现为三处——① 出网前的能力闸门 `require_capability`（`app/providers.py:132-151`，调用点 `:1000,1021,1042`：行内一旦声明过能力，缺该能力即在发送任何字节前拒绝；**声明为空视为「未描述」放行**，故存量行与 `EMBEDDING_*` 独立三键路径不受影响）；② 降级链里按能力把备选记成 `skipped` 并写明原因（`app/providers.py:918-929`）；③ 推理档判据 `supports_reasoning_effort`（`app/model_tiers.py`）。仍成立的部分＝能力只有 `chat`／`embedding` 两值（`app/providers.py:28-29`），更细的能力维度（工具调用／视觉等）无声明也无判据，且运行时层不消费该列。
2. **`runtime_provider_ref` 平台侧已有消费点，运行时侧验收仍未做**：该列把 Hermes Provider 桥到 OpenCode Provider——`app/providers.py:840,864` 取行内值、`app/execution.py:185` 透传、`app/opencode.py:59-80` 用它的非空值覆盖 `providerID`（空值才回落 `OPENCODE_PROVIDER`／`OPENCODE_MODEL` 的段），仓内 `tests/test_opencode.py:692` 与 `tests/test_providers.py:298-308` 锁住这条链路。**本行原文「平台侧无消费点」是 12-19 01:5x 的读数，已按 §11 v21 行更正**；仍不宣称桥接已通——运行时是否按该 `providerID` 装载属第 4 档（归另一执行者），且未经真实厂商验收。

**表述更正（业主 12-19 指令）**：上一轮汇报中「五层全部落地」的说法作废。准确表述＝**业主指令的前五项（覆盖七层中的第 1／2／3／4／5／6 层）已在 Hermes 平台层的工作树内实现并经本机替身取证；其中第 2 层与第 5 层各有一处能力未实现（第二协议适配器、成本与延迟维度），第 7 层 Embedding 不属本侧射程；全部实现均未装载进现役容器、未经真实厂商验证、仓内测试未同步通过**。分层职责与实施分工由业主 12-19 指令定档，**不再作为待裁事项回抛**（见 §9 与 §5.10）。

**12-19 05:1x 追加（本件 §11 v21 轮，业主「全部执行」令点名了其中的第二协议适配器）**：上行是 01:5x 的裁定原文，其中两处读数已被后续轮次改写，按只追加不回改裁定原文的方式在此归位——① 「第 2 层…第二协议适配器未实现」已闭合：`anthropic-messages` 适配器＋注册＋`GET /v1/admin/model-providers/protocols` 落工作树，第 5 层的成本／延迟两维仍 0 实现，该处结论不变；② 「均未装载进现役容器」需分档读：现役 api／worker（04:35 重建，运行 44 分钟）内 `app/opencode.py` 哈希 `d4149988c411fe30`＝宿主同值 ⇒ `runtime_provider_ref` 的平台侧消费代码已在现役，而现役 `app/providers.py` 为 `7bb0b48f7090682c` ≠ 宿主 `7f4230fb98e02ab3`、容器内 `grep -c anthropic-messages`＝**0** ⇒ 本批第 2 层代码与能力闸门**现役未装载**，与 §10.2 第 1 档「工作树已落地、现役未装载（本批部分）」一致（该分档在 05:29 之后由下面第 ④ 点改写）；③ 「仓内测试未同步通过」已随 05:1x 同步轮与本轮闭合，当轮实测＝**184 过／2 跳／0 红**（收集 186 节点，16.25 s，读数见台账 §21.14）。
**05:30:28 追加（改写上面第 ② 点的装载分档）**：并发方在 05:29:31 又做了一次重建（`docker inspect` 启动时间＝2026-12-18T21:29:31Z，镜像 ID 换成 api `41bbe5c8dcbb`／worker `a3f4d0a1aef6`，不再是 §21.11 那批的 `66b83c82fc58`／`138d4648dbaf`），本批第 2 层代码与能力闸门**已随该次重建进现役**＝容器内 `app/providers.py` sha16 `7f4230fb98e02ab3`＝宿主同值、`grep -c anthropic-messages`＝1、容器内 `Settings` 三读数＝`model_default_max_tokens 4096`／`opencode_turn_timeout_seconds 240`／`enforce_model_catalog True`、进程内 `GET /health` 200 与 `GET /v1/admin/model-providers/protocols` 回 `['anthropic-messages','openai-chat-completions']`。**该重建本侧 0 动作**，只做了只读复测（取证＝台账 §21.14 第 13 档）；仍未验证的两件＝装载后的真实厂商首轮（含 Messages 协议）与按能力拒绝在现役的实际调用记录。

## 6. 待业主提供的物料（缺一项即对应需求 BLOCKED）



| 物料 | 槽位 | 卡住的需求 |
| --- | --- | --- |
| 通义千问 API Key（待业主：12:1x 复测运行时A 内仍 33 位假值，库内千问厂商行无密钥） | `OPENCODE_AGENT_DEFAULT_API_KEY`（容器内叫 `OPENAI_API_KEY`） | B-01、B-02 |
| OpenAI API Key（待业主：12:1x 复测运行时B 内仍 33 位假值） | `OPENCODE_AGENT_2_API_KEY`（同上） | B-01、B-03 |
| Vercel 项目（组织 ID＋项目 ID，或授权我建）（暂缓：业主 12-19 08:2x 裁通道 B、公网不开放） | `VERCEL_ORG_ID`／`VERCEL_PROJECT_ID`，Root Directory＝`web` | B-06 |
| 后端部署目标平台与公网 HTTPS 地址（待业主：§9 待裁表第 4 行仍列为待业主提供） | 边界第 4 条已写明由业主指定 | B-07 |
| GitHub 提交与推送（版本库写入只能业主本人）（部分完成：提交已由业主执行至 `85ce44b`；12:1x 复测远端停在 `d75e8e1`＝本地领先 3） | `origin`（SSH，已可达） | B-04 及 B-05／B-06／B-08 全部下游 |
| 远端读数通道（待业主：12:1x 复测 `gh auth status`＝令牌仍失效） | 本机 `gh` 令牌已失效，需重新登录或另给只读令牌 | B-08 的「CI 全绿」验收 |
| 运行时出网通道（部分完成：AMD 免费线 07:23 拨通 1 次；`api.openai.com` 12:1x 复测仍落 `199.59.149.244`＝未修） | 容器 DNS 污染或代理暴露（§15 实测） | B-02、B-03、B-08 端到端 |
| ~~文档线是否入库~~ 已裁已落地 | 见 §0 裁定 ②：`.gitignore` 改 `docs/*` ＋ `!docs/phase-b-plan.md`，本件已可被 `git status` 看见（`?? docs/phase-b-plan.md`）；既有台账件的跟踪状态未变 | 无（该项不再卡 B-04） |

## 7. 实施顺序

| 步 | 动作 | 前置 | 出口判据 |
| --- | --- | --- | --- |
| 0 | 业主批准本件（验收第 6 条的门禁）　现况：已批 PASS（批准记录＝§0 与 §11） | — | 批准记录入 §11 |
| 1 | 物料到位（§6 前四项）　现况：未完成（§6 八项里两把 Key、目标平台、远端通道均待业主） | 步 0 | 两把 Key 在仓外 `deploy.env`／平台 Secret 内可读，且未进版本库（`git check-ignore` 复测） |
| 2 | B-01：两份 OpenCode Provider 模板落 `deploy/`，真 Key 注入两运行时　现况：未执行（两运行时 `OPENAI_API_KEY` 仍 33 位假值） | 步 1 | 容器内 `OPENAI_API_KEY` 长度＝真值长度且非 33 位假值（只报长度） |
| 3 | B-02／B-03：写两卷 `opencode.json`＋改两 Agent 的 `model`，随下次正常重启生效　现况：部分完成（写卷与装载已过；真实厂商首轮经 AMD 线拨通 1 次，DashScope 分离未做） | 步 2，且 §16 已批的 `gpt-4o-mini` 声明一并写入 | 重启后 `/config` 的 `hermes.models` 含目标型号；一轮任务返回非空且来源为真实厂商 |
| 4 | B-04：业主提交并推送（含 `18c1e70`／`1931a4a` ＋ 工作树 18 项）　现况：未完成（远端 `d75e8e1`，本地领先 3 提交） | 步 3 | `git ls-remote` 上 `hermes-opencode` 的 SHA＝本地 HEAD；`git status --porcelain` 干净 |
| 5 | B-08：CI 首跑＋端到端用例（需点名授权）　现况：未完成（CI 已首跑＝backend 红于 `Unit and API tests`；端到端真实线未执行） | 步 4 | Actions 三 job 全绿读数；端到端用例真实非空 diff |
| 6 | B-05：镜像构建发布工作流　现况：部分完成（`sha-d75e8e1` 已发布；`image.yml` 触发面收窄件未推送） | 步 4 | ghcr 上出现 `latest` 与 git SHA 双标签，且 SHA 标签对应当前提交 |
| 7 | B-06：Vercel 发布（Root Directory＝`web`、`VITE_API_URL`＝步 8 的公网地址；若先于步 8 则用占位并预告重发）　现况：暂缓（业主 12-19 08:2x 裁通道 B、公网不开放） | 步 4 | 公网 URL 打开后台页非空白、能登录取数、控制台无报错 |
| 8 | B-07：后端上云并配 `CORS_ALLOWED_ORIGINS`　现况：未开始（目标平台待业主） | 步 6（镜像）＋业主定平台 | 公网 HTTPS API 健康检查 200；前端跨域取数成功 |
| 9 | 公网端到端复跑 B-02／B-03 两条链　现况：未开始（依赖步 7＋8） | 步 7＋8 | 页面上两 Agent 各出一次真实模型回复，读数入台账 |

> 步 7 与步 8 有循环依赖（前端构建期需要后端地址，后端 CORS 需要前端域名），故按上表先 8 后 7 收口，或 7 先发预览、8 定档后重发一次生产。

## 8. 风险与应对

| 风险 | 后果 | 应对 |
| --- | --- | --- |
| 真实 Key 经输出／日志泄露 | 需按「出现在输出里就算暴露」轮换，且接收方先行 | 全程只报键名与长度；Key 只落仓外 0600 件或平台 Secret；不落任何会话输出 |
| 运行时出网被 DNS 污染 | B-02／B-03 即使有 Key 也拨不通 | 先修出网（换 DNS 或把代理暴露到网关），再取「鉴权成功」读数；不通即记 BLOCKED，不改判据 |
| 远端仓库为私有 | Actions 现按**金额**计量（文档核实：Free 12 美元／Pro 18 美元每月），GHCR 免费存储仅 500 MB 且与 Actions 产物共用 | 步 6 前量一次私有／公开与预期构建次数；超限要么公开仓库要么换构建位置 |
| `docs/` 被忽略导致方案件不在版本库 | 需求唯一源只住在单机 | §6 末行请业主裁一句：改 `.gitignore` 放行文档线，还是接受方案件仓外 |
| `build-args` 写法踩坑 | 镜像构建失败 | 按官方口径「每行一个参数」写，逗号不当分隔符 |
| 缓存读不到 | 每次全量重建、耗时上升 | `gha` 缓存只对当前／基础／默认分支可读（文档核实），非默认分支首跑慢属预期，不判故障 |
| 镜像内容 ≠ 工作树 | 线上跑的不是当前代码 | 现役 `demo` 栈即用本机既有镜像（不重建）；发布链一律以 git SHA 标签为准，禁用「同 tag 覆盖」 |
| Vercel 环境变量改了不重发 | 公网页面仍指旧地址或 `localhost:8000` | 改 `VITE_API_URL` 后必须重发生产，并在页面上实测取数成功 |
| 配置卷写入不重启不生效 | 判据看似红 | 依 §12 结论，写卷与生效之间必须有进程重启；本批按业主裁定随正常重启 |
| Git 写入越权 | 违反全局永久禁止事项 | 提交／推送全部由业主执行，AI 只做只读查询 |

## 9. 待裁与未核实清单

待裁／待重议：

| 项 | 状态 | 依据 |
| --- | --- | --- |
| 前端发布方式（Vercel Git 集成 vs 本仓 Actions OIDC） | 已裁 PASS，不再待裁 | §0 裁定 ① |
| `docs/` 忽略规则为需求唯一源放行 | 已裁 PASS 且已落地 | §0 裁定 ②，`.gitignore` 现第 8～9 行＝`docs/*` ＋ `!docs/phase-b-plan.md` |
| B-07 目标架构：**OpenCode 运行时实例数与隔离粒度** | **已裁定档，本件不再列为待裁事项（业主 12-19 指令）**＝分层架构与实施分工已定：本侧＝Hermes 平台层，另一执行者＝OpenCode 运行时层，**Hermes Provider 与 OpenCode Provider 各自保留、分别承担平台侧与运行时侧职责**；实例数与隔离粒度属**运行时层射程**，该层现行裁定见台账 §23.1（C-8＝每厂一行带 `runtime_provider_ref`，未填回落现役单枚键）。原「双实例＝目标架构」的撤回（§0.1）仍有效，但**不得再当作需要业主重裁的开放问题回抛** | 业主 12-19 指令；§0.1／§5.10；台账 §23.1 |
| B-07 目标平台的机器与公网 HTTPS 地址 | 待业主提供 | §6 第 4 行 |
| **独立问题 A**：OpenCode Provider 的标识值是否由 `hermes` 换成厂商名（`openai`／`dashscope`／`qwen`／其它自定义名，含两家是否各用一个值） | **已裁暂缓（业主 12-18 18:1x 裁定第 1 项）＝处置终态**：标识值**暂时保留 `hermes`**，待厂商接线方案确定后**与 DashScope 配置分离合并处理**，不单独实施。暂缓期内两卷 `provider` 键名、`.env` 与模板件键名一律不动；本项不得再当待裁问题重提，也不得代替 §5.10 的架构选择 | 业主 18:1x 裁定第 1、3 项；落点实测见 §0.4 |
| 台账 §16 已批的 `gpt-4o-mini` 拟落件是否随命名重议作废重出 | **已收敛，不再待裁**：该件已按原批准范围写入两卷（只增 `models` 声明，未改 `provider` 键名），18:0x 裁定 N-4 判 PASS 且不再标未实施；「随命名重议作废重出」的前提未发生 | §2 追加表＋业主 18:0x 第 1 项 |
| **独立问题 B**：`README.md` 与历史台账是否全线统一到两层措辞（§0.3 口径） | **已裁口径＝只追加归层注（业主 18:1x 裁定第 2 项）**：历史台账**不回改**、另一执行者 §19／§20 **不动**、历史取证记录不破坏；`README.md` 与 `.env.example` 的现行措辞**可另行统一**，但属**另次点名**，本轮未动一字 | 业主 18:1x 裁定第 2 项；未归层行实测分布见 §0.4 |
| **多供应商契约同步（18:4x 新增，12-19 01:5x 点名复跑后更正）**：存量断言是否需按 §5.11 的新契约改写、并跑一次 pytest | **已点名复跑＝同步面零改动**：全套 **95 过／0 红／退出码 0**；同步面已由另一执行者台账 §23.10 落在工作树（`git diff --stat -- tests/`＝5 件 709 增／84 删），**无存量红可再同步，本侧测试代码 0 行改动**。**更正 v10 行的旧定性**＝`tests/test_api.py:37`／`:176`／`:816`／`:1175` 四处 `openai-compatible` 虽仍在场，但全部位于 `patch("app.providers.chat_completion", …)` 的**替身载荷**内、不与产品出参对撞（产品侧现回 `credentials.provider_id`，`app/providers.py:231`），不会因契约变更而红。**该点名已于 12-19 02:4x～03:0x 到齐并落地**＝六面新契约用例已入仓（见 §11 v13 行与台账 §21.10），全套 **149 过／0 红／退出码 0**，17 项变异反证全红；本行「0 命中」的定性以 v13 为准 | 台账 §21.9.2～§21.9.5、§21.10；§5.11 取证段 |

**12-19 04:5x 收口新增两项登记（业主收口第 6／7 项，均为「登记」而非本轮修复）**：

**遗留事项归类（业主 12-19 04:5x 收口令：末尾登记的事项不再统一写「待 Owner 点名」，按现有裁定分四类；四类均不阻塞本轮平台层交付，本侧一律不擅自启动）**：

| 类别 | 事项 |
| --- | --- |
| **暂不实施**（已有裁定，本轮不启动） | ~~真实厂商调用（收口第 5 项 NOT EXECUTED）~~ 该格已被业主 12-19 07:2x 令推进为「执行一次」并拨通 AMD 免费线（台账 §21.22、§10.2 第 3 档），划掉句为 04:5x 时点值保留为历史判据，本行其余项不受影响；独立问题 A＝OpenCode Provider 标识值改名（12-18 18:1x 裁暂缓，值仍 `hermes`）；跨任务成本／延迟两维（12-19 第 3 项继续暂缓）；Mihomo 代理（业主本人自办） |
| **独立问题**（与平台层结项解耦） | 独立问题 B＝`README.md`／历史台账措辞全线统一（已裁＝只追加归层注，历史行不回改）；§5.10 的归档候选处置；两层命名的历史行归位 |
| **后续阶段事项**（须另次授权才动） | N-6 修复的**现役装载**与存量节点 `tests/test_providers.py:310` 的同步＋全套 pytest 复跑（修复本身已于 12-19 05:0x 落工作树，见 §9 登记表 N-6 行与台账 §21.12；节点同步已于 05:1x 点名完成＝台账 §21.13，**现役装载仍未执行**，当轮实测现役 `app/providers.py` `7bb0b48f7090682c` ≠ 宿主 `7f4230fb98e02ab3`；该句为 05:1x 时点值，05:30:28 复测＝并发方 05:29:31 的重建已把两侧改动一并装载（容器内＝宿主同值 `7f4230fb98e02ab3`），本项的「现役装载」半边由那次重建完成、非本侧执行，取证见台账 §21.14 第 13 档）；`ENFORCE_MODEL_CATALOG` 偏离的处置；Embedding 厂商独立链收尾；§7 步 5～9（CI 首跑、镜像发布、Vercel、后端上云、公网端到端复跑）；Git 提交与推送（业主职责，本侧 0 次）。**12-19 05:1x 本行移出两项**＝「第二协议适配器」与「厂商管理后台前端页面」：业主「全部执行」令点名了它们，均已落工作树（适配器 `app/providers.py:22,416-653`、前端厂商管理区 `web/src/main.jsx:58-73`（字段说明）＋`:414-604`（列表／协议清单／增删改查）；取证见台账 §21.14），05:29:31 那次并发重建已把两者装载进现役（本侧 0 动作，只读复测见台账 §21.14 第 13 档），本项只剩「真实厂商验收」，不再是「须另次授权才动」 |
| **尚未验证**（不得写成已实现） | 真实厂商第二轮与并发下的业务调用（Chat Completions 协议首轮已于 12-19 07:2x 由现役拨通一次，见台账 §21.22；`anthropic-messages` 协议仍为厂商侧 0 次拨号，仓内与本机用例只打 127.0.0.1 替身。原句「真实厂商首轮业务调用／厂商侧 0 次拨号」＝04:5x 时点值，对本协议已作废、对该协议仍成立）；`runtime_provider_ref` 的**运行时侧**消费行为（平台侧消费点已在现役，见 §5.11.1 第 2 条）；`capabilities` 闸门在现役的行为（代码在工作树、现役未装载）；目录开闸时机在仓内用例中的约束；容器侧目录派生回归的常态化；starlette 弃用警告的处置影响（12-19 05:1x 复测＝装了 `httpx2` 2.18.1 时 starlette 1.11.0 的 `TestClient` 走 httpx2 路径、`/health` 调用 **0 条 warning**；用 `/tmp/noh2` 垫片把 `import httpx2` 改成 `ModuleNotFoundError` 复现回落 httpx 0.29 路径，该路径的告警在 **import 期**发出、上面的计数器捕不到 ⇒ 「回落路径告警条数」仍未取到独立读数，只登记 shim 生效与日志源从 `httpx2` 变 `httpx` 两项差异；`requirements-lock.txt` 未列 `httpx2`，因该锁件是镜像运行时锁、测试件走 `pip install -e ".[test]"`）；ECS 侧实测（`nginx -t` 本机 **未执行**——宿主无 nginx 二进制；`docker compose !reset` 语义仅在 Compose 5.6.1 本地渲染验证）；Actions 远端首跑（本批只 `actionlint`/静态核过引用） |


| 登记项 | 类别 | 事实与依据 | 后续要求 |
| --- | --- | --- | --- |
| **缺陷 N-6：只读接口产生生产库写入** | **缺陷待修**（本侧登记，未改代码） | `app/providers.py:448-461` 的厂商清单读取函数在两处写库＝内置行缺失时插入（`_seed_builtin`）＋内置行声明为空时补默认并 `db.commit()`。写入口径不止管理接口：`app/routes/providers.py:92`（GET 厂商清单）、`app/routes/models.py:57` 与 `app/routes/agents.py:49`（目录准入判定经 `model_catalog_refs`）、`app/routes/agents.py:71`（经 `provider_options`）都会走它。两枚独立证据＝① 台账 §23.11.6 记录一次 GET 令 `model_providers` 由 0 行变 4 行；② 本轮（04:3x）同列为 0 条型号，04:36 一次带密钥 GET 后复测为 1 条（补进 `gpt-4o-mini`） | 业主收口第 6 项＝**破坏只读语义，后续应修正为「读取不产生写入」**，不得再借查询接口隐式改生产数据；**本轮已发生的那条写入如实保留，不做未经核实的回滚**。补种与自愈应移到迁移／显式管理动作／写入路径。修复属改产品代码，另次授权 |
| **配置偏离：`ENFORCE_MODEL_CATALOG`** | **配置偏离（先记录实际状态与影响，不写成既定配置）** | 现役 api／worker 实测 `ENFORCE_MODEL_CATALOG=true`；仓内三处默认全为关＝`app/config.py:48`、`docker-compose.yml:84` 与 `:140`（`${ENFORCE_MODEL_CATALOG:-false}`）、`.env.example:72`。偏离值只存在于仓外 `~/.hermes-oc/deploy.env:10`，改动落在台账 §23.11.6 那一轮（03:2x～03:3x）。影响读数＝目录参与拦截，越目录的建／改 Agent 请求返 422（§23.11.6 三条拦截反证）；本轮复测 13 个存量 Agent 全在派生目录内、目录外 0，故**当前无存量误挡**。校验缺口＝仓内无任何一件比对「仓内默认 vs 仓外实际值」，该偏离不会被检查件发现；`tests/` 内也无目录开关时机的断言 | 业主收口第 7 项＝**只登记实际状态与影响**，不擅自扩大为其他配置变更；是否回退为 false、还是把 true 转为正式配置并补仓内对账，由业主裁 |

未核实（**七项**；前六项经业主 12-18 14:1x 裁定**继续标记 PENDING**——不得把推测写成已验证事实，不得用其他平台的行为代替实际平台核实；第 7 项系业主 18:1x 裁定第 1 项点名新增并要求验证）：

- `opencode.json` 的 `env` 是否接受 `OPENAI_API_KEY` 以外的变量名（§5.0）。17:5x 只读复测＝两卷 `env` 现仍为 `["OPENAI_API_KEY"]`，即该项**仍未被验证过**，不是已选定的安全写法。
- GitHub 文档未给含空格 `build-args` 值的转义规则；未给「需先开启的组织／仓库 OIDC 开关」；未给 Docker 构建专属的每仓缓存容量数字。
- Vercel：Root Directory 设为 `web` 后，仓根的 `vercel.json` 是否仍被读取（官方未述），故本方案把配置放在被检测的 app 根一侧。
- Vercel CLI 无官方钉版建议，实测 `npm view vercel` 现值 69.5.0（非文档口径）。
- CI 远端实际运行结果：`gh` 令牌失效，0 条读数。
- Compose 覆盖件里取消基础件端口发布的**写法与生效结果**：文档层面已回收一份核实件（出处见 §11 v2 行），但**未在目标 ECS 机器上实测**，且该项属「其他平台的文档口径」，按上述裁定仍记 PENDING。§5.7 第 3 条强制要求的落地写法在实测前不得当作已定。

- **自定义端点的注册行为在新键名下是否不变（业主 18:1x 裁定第 1 项点名）**：18:1x 只读取证＝现役运行时 `GET /provider` 回 **331** 项、其中内置 `openai` 与 6 个 `alibaba*` 已占名，我们自填的 `hermes` 与内置项并列（`name=Hermes 自填端点`、2 个模型、`npm=@ai-sdk/openai-compatible`＋`api`）。业主明确：**不得仅凭这份 331 项列表认定新键名可用**——改键名后 OpenCode 是否仍按自定义端点注册（而非落到内置鉴权流程）从未实测，验证形状＝一次性容器内改名后打 `/config`＋`/provider` 并核模型可见性。该项在 A 暂缓期内不实施，解除时机随厂商接线轮。
第 6 项与 B-07 的关系：撤回的根据正是本清单缺少充分审查，因此本清单是重议的前置输入，不是重议的结论。

## 10. 门禁与状态

- 实施门禁（17:5x 更正）：本件仍是方案唯一源，实施须业主批准；但「代码／配置未动一行」这句已不成立——14:3x 两卷 `opencode.json` 已写入、14:39～14:52 已合并重建装载（N-3／N-4 入现役，执行者是另一会话且经业主点名），见 §2 追加表与台账 §19／§20。平台侧 `app/` 代码在本仓工作树内仍为改动未提交状态，Git 写入 0 次。
- **基线认定（业主 12-18 18:0x）**：业主认可 v7 的**现况判定内容**为当前阶段 B 现况基线，后续对现况的引用以本件 §2 追加表为准，**不得再沿用 14:1x 那一轮的读数**（含「实施＝NOT EXECUTED／六容器仍是 13:1x 那代／两卷未写」）。本次升 v8 只做业主裁定的归位与剥项，**未新增任何现况读数、未改任何配置**。
- 状态口径（18:0x 定档）：方案＝**v7 内容认可为基线**（本件现记 v8，v8 只做裁定归位未新增读数）；① ② 已裁生效，③ 部分撤回；两层命名已裁定且各自保留，**不再列为待裁事项**＝§0.3；实施＝**部分已执行**（N-3 代码已入现役、N-4 两卷已写并装载且判 PASS；B-01 真 Key／厂商 `api` 分离／B-04～B-08 仍 NOT EXECUTED）；运行时验收＝未验证；CI 远端读数＝0 条（取不到，非通过）。
- **N-3／N-4 收敛**：业主 18:0x 第 1、2 项裁定——N-4 已写入两卷并经合并重建，模型声明与运行时装载均 PASS，**不再标记为未实施**；N-3 以现役进程读数判 PASS。两项**不得再作为未决缺陷在后续汇报中重提**（同 13:3x 处置终态口径）。
- **18:1x 两项终态口径**：独立问题 A（`provider.hermes` 标识值）**暂缓＝保留现值**，与厂商接线方案、DashScope 分离合并处理，不得再当待裁问题重提，也不得由它代裁 §5.10；独立问题 B（措辞统一）**口径＝只追加归层注**，历史台账不回改、另一执行者 §19／§20 不动，`README.md` 与 `.env.example` 的现行措辞统一需另次点名。本件 §0.4 是取证登记而非文档变更执行记录。
- 18:1x 探针轮与裁定轮的写入面：本件与台账的文字更新（含 §0.4 新增、§9 两行改标终态、§5.10 加代裁禁令、§9 未核实由六项增为七项）；`README.md`、`.env.example`、`deploy/` 样例件、配置卷、`app/` 代码、容器、环境变量、Git、测试执行 **各 0 次**，业主已认可「零写入状态成立」。
- **时点限定**：下行的「0 次」只描述 14:1x 那一轮，14:3x／14:39～14:52 两轮已改写卷并重建容器（业主点名），不得再当全局现况读
- 该轮（14:1x）内为 0 的动作：代码／生产配置／容器／Git 写入／测试执行（业主 14:1x：「当前不需要新增任务拆解，也不需要动代码、配置或运行栈」）。§5.9／§5.10 自 14:1x 起冻结，不再扩展。
- 边界自查：`.env`、`demo/.env.demo`、`test.db`、`web/dist`、`*.egg-info` 实测已被忽略；`workspaces` 目录当前不在盘上，但 compose 默认值指向仓内（§2 补充第 3 条）。
- **18:2x～18:4x 平台层多供应商轮（本侧写入面，业主 18:2x 指令开工前五项）**：`app/` 与 `migrations/` 代码已落工作树（含 §5.11 五层与 N-5 修复），**Git 写入 0 次、现役容器 0 次重启、配置卷 0 次写入、真实厂商 0 次调用、pytest 0 次执行**。因此本节上述「基线现况」在本轮只新增**工作树**一项，现役进程仍未装载本轮代码；装载须并入下一次计划内重建，与另一执行者 §23 那批同批，不单独重开 N-3／N-4。

### 10.1 后续汇报的三档口径（业主 12-18 18:0x 第 3 项要求，强制）

任何阶段 B 汇报必须把事项归入下表三档之一，档位不同不得互相顶替、不得合并成一句「已完成」：

| 档 | 含义 | 判定证据 | 当前成员（12-18 18:0x 定档，12-19 08:1x 逐格按现值更正） |
| --- | --- | --- | --- |
| **已落地配置** | 盘上／卷内／现役进程里实际存在且当轮读过的值 | 文件哈希＋容器内读数＋进程内读数三对得上 | 两卷 603 B／`8695a05b480c87a8`／`models` 含 `gpt-4o-mini`；两运行时 `/config` 装载同值；N-3 `retries=2`／`seconds=8`；容器内代码 `334cffe71ccfd204`＝宿主；死注入 absent×4；`.gitignore` 文档线放行；`deploy.env` 持久件 |
| **未验证的厂商接线** | 配置已就位但取值方式／生效链路未被目标平台实测过 | 无实测读数即记 PENDING，禁止以他平台文档或写法偏好代证 | 两卷 `provider.hermes.api` 仍同指 `https://api.openai.com/v1`（千问侧 DashScope 分离未做）；`env` 是否接受 `OPENAI_API_KEY` 以外的变量名＝§9 未核实第 1 项，**保持 PENDING，不得视为已选定写法**；真实 Key 未投递 |
| **未执行的真实请求** | 到厂商端点的实际业务调用 | 只有 200＋非空正文才算命中，其余记未执行／BLOCKED | 现值＝真实厂商业务调用已发生 **1 次**＝12-19 07:23:06 现役全链路（API 202 → 落库 → Redis → worker → `httpx POST https://developer.amd.com.cn/radeon/api/v1/chat/completions` HTTP 200 → 终态 succeeded，应答 `"ping"`、用量 39、厂商回传 `cost=7.28e-06`，台账 §21.22）；格内原句「两家厂商真实请求 0 次」＝12-18 18:0x 时点值，保留为历史判据。仍未拨两条＝OpenRouter 免费线（密钥真实存在但 0 个 Agent 绑定）与第二种线协议（六行厂商 `protocol` 全为 `openai-chat-completions`，无对象行）；`api.openai.com` 在容器内解析仍被 DNS 污染（§20.10 未变），拨号失败不计入 N-3 失效 |

剩余技术缺口业主 18:0x 第 3 项原文＝「两卷 OpenCode Provider 仍同指 OpenAI、DashScope Key 注入方式尚未验证、两家厂商真实请求尚未执行」，与上表逐条对应；除这三项外，阶段 B 现况基线内无其他已知技术缺口。**现值更正补句（12-19 08:1x，业主点名补；上面引号内为业主 18:0x 原文照录、一字未动）**＝①「两卷 OpenCode Provider 仍同指 OpenAI」**仍成立**＝08:17 两运行时 `GET /config` 实测 `provider.hermes.api` 均为 `https://api.openai.com/v1`、`env` 均仍只 `["OPENAI_API_KEY"]`、`models` 仍为 `gpt-4.1`＋`gpt-4o-mini`；②「DashScope Key 注入方式尚未验证」**改为按现况表述**＝千问（DashScope）那条厂商行 `api_key_encrypted` 长度 0（08:17 实读，六行中只有 `AMD Token Factory (free quota line)` 164 与 `OpenRouter (free quota line)` 184 两行带密钥），所以那家的密钥注入仍未验；但「注入方式」这件事本身已不是空白——平台厂商表的 `api_key_encrypted` 这条路经 07:23:06 那次全链路应答证实可用（台账 §21.22），未验的只剩卷内 `env` 是否接受 `OPENAI_API_KEY` 以外的变量名（§9 未核实第 1 项，仍 PENDING）；③「两家厂商真实请求尚未执行」**已不成立**＝真实厂商业务调用已发生 1 次（§21.22），仍未拨的是 OpenRouter 线与第二种线协议；④ 末句「无其他已知技术缺口」需限定＝18:0x 之后新增的已知缺口另有四项＝成本／延迟未进结构化列（§21.22 第 8 档第 ⑤ 项）、第二种协议适配器仍未在仓内注册、持续集成远端首跑 0 次、公网发布面 B-05～B-07 未做。

### 10.2 本轮状态五分（业主 12-19 指令，强制分档记录）

业主 12-19 指令原文要点＝「状态必须分开记录」并逐条给出下列五档，本节按该顺序收录，**任何一档不得用另一档的读数顶替**（尤其不得以替身探针的 118 项绿、或以另侧声称的测试全绿，把第 2／3 档改写成 PASS）：

| 档 | 业主判定的状态 | 本侧当轮实测支撑 |
| --- | --- | --- |
| 1 平台层代码 | **PASS（业主 12-19 04:5x 收口第 1 项）**＝工作树已落地，**现役已装载**（业主 12-19 04:3x 点名合并重建；本行原文「尚未进入现役容器」＝03:5x 时点值，保留为历史判据） | 重建后三侧对撞＝28 份 `app/*.py` 宿主＝api＝worker 同哈希；本轮实际装载差量只有 4 份（`app/config.py`／`app/providers.py`／`app/routes/agents.py`／`app/routes/models.py`＝§23.12.4 目录单一源批），余下 §21.6 主体在 03:27 那批已进现役；`/health` 200、派生目录 11 条、13 Agent 目录外 0、双运行时 `/config` 200 未回归。Git 仍 0 提交（HEAD `1931a4a`）。**12-19 05:0x 起工作树又出现新的未装载差量**＝N-6 修复两份文件（`app/providers.py` `9e230f2746d2049d`／`app/routes/providers.py` `0ddf27c7bca6f8c0`，台账 §21.12），现役仍是 04:35 那批、仍含「读取产生写入」的行为；本档 PASS 的射程止于 04:35 装载的那批。逐条读数＝台账 §21.11 |
| 2 仓内测试 | **PASS（业主 12-19 04:5x 收口第 4 项；12-19 08:1x 按业主点名改格）＝**204 过／2 跳／0 红／退出码 0（12-19 06:13:01 全套实跑，台账 §21.19 第五档），新契约已有仓内用例，真实厂商不由仓内用例证明**；原标注「149 过／0 红」＝12-19 03:0x 时点值，保留为历史判据；本轮无代码改动，**不要求重复跑测试**；该读数**不代表真实厂商验证通过**。标注由业主 12-19 03:1x 裁定改写（其 12-19 第 2 项原句「仍有 8 红，不能标记测试 PASS」＝12-18 时点值，自本行起作废并保留为历史判据） | 本侧 12-19 01:5x 按点名复跑实测＝**95 过／0 红／退出码 0**（`.venv/bin/python -m pytest tests -q`，1.85 s；节点分解 26＋25＋17＋13＋7＋6＋1＝95）；成因＝§23.10 的三组同步已在盘上，本侧测试代码 **0 行改动**。**是否据此撤除「8 红」标注由业主裁**——本件只登记新读数、未改业主原句（台账 §21.9.6）。绿的半径同时限定：01:5x 那次读数只证旧契约未回归（当时新契约键在 `tests/` 内 0 命中）。**03:0x 复跑＝149 过／0 红／退出码 0**（＋54 节点，新契约六面已有仓内用例并以 17 项变异反证证其非恒真），仍**不构成真实厂商验证**；业主「仍有 8 红」原句照录未改。**08:1x 改格补记**＝① 入账值 204 本身仍是时点值：其后被测树又变（`app/routes/agents.py` 06:10／`tests/test_namespaced_model_binding.py` 06:11 新增／`tests/test_phase_b_e2e.py` 07:32），07:3x 之后各轮自报「全套未跑」⇒ 现况＝全套未跑，重跑需业主点名；② 08:0x 机读的两把尺＝`tests/` 11 份 `test_*.py`、172 个 `def test_` 函数，函数数不等于 pytest 节点数，两把尺不互推；③ 07:23:06 现役侧已有一条真实厂商应答（§21.22），它不改写本档读数、本档也不替代它；④ §21.23 新增三枚 AMD 节点读数＝2 过／1 跳（真实线那枚受三闸门控、默认跳过），该轮全套未跑 |
| 3 真实厂商接线 | **已执行（业主 12-19 07:2x 令「真实厂商验证 NOT EXECUTED → 执行，用最小流量 token」**）＝OpenAI Chat Completions 协议在现役侧已有一条真实厂商应答（07:23:08，AMD 免费额度线，异步全链路，39 tokens，厂商回传 `usage.cost=7.28e-06`）。本行原文「NOT EXECUTED／真实厂商请求 0 次／保持现状不启动真实厂商调用」＝04:5x 收口第 5 项的时点值，自本轮起作废并保留为历史判据；**「替身请求不算真实厂商验证」的口径未改，本轮那条不是替身** | 现役侧实测＝`POST /v1/tasks`（202）→ 落库 → Redis → Celery worker → `httpx POST https://developer.amd.com.cn/radeon/api/v1/chat/completions` → **HTTP 200** → 终态 succeeded（`duration_ms=959`，首次轮询即 terminal）；`provider_attempts` 一条 succeeded＝无降级无重试；厂商身份由两把尺支持＝安全传输层证书 `CN=*.amd.com.cn`（DigiCert）与匿名请求得 401 `Login required`。**仍未覆盖四件**＝OpenRouter 免费线（密钥真实存在但 0 个 Agent 绑定）、第二种线协议（六行 `protocol` 全为 `openai-chat-completions`）、`capabilities` 按能力拒绝的现役现场、真实厂商第二轮与并发。另库内已有一条 05:28 的 succeeded 记录属未被登记的历史读数、作者不可归因（台账 §21.22 第 7 档）。全文＝台账 §21.22 |
| 4 运行时层 | 本轮未执行，**归另一执行者** | 本侧对配置卷、`opencode.json` 键名、C-8 运行时粒度 **0 改动**；`runtime_provider_ref` 的运行时消费属本档，平台侧不代证 |
| 5 文档 | 方案 v10、台账 §21.6／§21.7 已登记 | 本轮再升 v11→v12→v13（新增 §5.11.1／§10.2，改写 §9 两行与 §5.10 归档注，01:5x 测试轮补记）＋台账 §21.8／§21.9；Git／容器／配置卷／真实厂商请求 **各 0 次**，pytest 12-19 执行 **1 次**（业主点名） |

与 §10.1 的关系：§10.1 的三档（已落地配置／未验证的厂商接线／未执行的真实请求）仍是阶段 B 全局汇报口径；本节第 1／2／4 档补的是「落地到哪一层」与「测试是否通过」这两件 §10.1 未覆盖的状态，二者叠加使用，不得相互替换。

## 11. 版本记录

| 版本 | 日期 | 变更 |
| --- | --- | --- |
| v0 草案 | 2026-12-18 | 收录 Owner 三张图需求原文；§2 为实测更正；§5 待平台文档核实件回收后补全 |
| v1 待批 | 2026-12-18 | 补齐 §5～§10；平台事实经上下文文档核实件回收后落地。核实出处：Vercel Root Directory 属项目设置且 `vercel.json` 无该键（`vercel.com/docs/builds/configure-a-build`、`/docs/project-configuration/vercel-json`）、Vite 预设自动 `vite build`＋`dist`（`/docs/frameworks/frontend`）、改环境变量须重发（`/docs/environment-variables/managing-environment-variables`）、Actions 侧 `id-token: write`＋`vercel/authenticate-cli-action@v1.0.0`＋需同给 `VERCEL_ORG_ID`/`VERCEL_PROJECT_ID`（`/docs/cli/oidc`、`/docs/cli/deploying-from-cli`）、`--prod` 才进生产（`/docs/cli/deploy`）；GitHub 侧 GHCR 推送需 `packages: write` 与登录动作版本主号（`docs.github.com/en/actions/tutorials/publish-packages/publish-docker-images`、`github.com/docker/build-push-action`）、`build-args` 换行分隔（同上）、`gha` 缓存 10 GB／7 天与分支可读范围（`docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching`、`docs.docker.com/build/cache/backends/gha`）、`latest` 对分支需 `enable={{is_default_branch}}`（`github.com/docker/metadata-action`）、Actions 计费改金额制（`docs.github.com/en/billing/concepts/product-billing/github-actions`）、GHCR 免费额度（`/en/billing/concepts/product-billing/github-packages`）。 |
| v2 资料 | 2026-12-18 14:1x | 业主裁定：本节各条作为阶段 B 方案的**技术依据保留，不需要重新调查或重复核实**，逐条来源即上行的文档出处。本轮另回收一份 Compose 合并语义核实件（出处：`docs.docker.com/compose/compose-file/05-services`、`/compose/compose-file/interpolation`、`/compose/how-to/extend-a-compose-file`）——覆盖件中 `ports`／`volumes` 为基础件条目**追加**而非替换；官方给出 `!reset`／`!override` 标签（`!override` 标注需 v2.24.4＋），裸写空列表不产生清除效果；`networks.internal: true` 有文档；变量插值优先级＝shell ＞ `--env-file` ＞ `.env`；`!append`／`!keep` 在官方页未出现。**以上仅为文档口径，未在目标 ECS 实测，§9 未核实第 6 项仍记 PENDING。** |
| v3 | 2026-12-18 14:1x | 裁定 ③ 部分撤回登记：新增 §0.1，双 OpenCode 实例不再作目标架构；§5.0／§5.7 实例数前提标 `待重议`，§5.9／§5.10 标 `冻结` 并逐行登记受影响条目（§5.9 的 25 行＝直接 12／间接 3／无关 10；§5.10 的 15 键＝随实例数变 7／无关 8）；§9 待裁项按 ① ② 收敛成表、未核实清单补齐第 6 项且六项全保持 PENDING；§6 末行（文档线入库）标已裁已落地；§10 存量测试读数按台账 §18 更正为 94 过／0 红。**本行系补记**：上一轮脚本定义了该行文本却未插入文件，当时 §11 只到 v2，现按实测补上。 |
| v4 | 2026-12-18 14:2x | 登记业主命名分层修订：**停止扩展 `hermes` 服务商标识**，先统一平台层／运行时层／厂商层命名再定实例数。新增 §0.2（四层实况表＋改名波及面量化＋需重出材料清单）；§5.0 的「服务商标识继续统一用 `hermes`」作废改述；§5.2／§5.3 写卷项标 `待重议`；§9 待裁表增两行（目标标识名、§16 拟落件是否重出）。本轮仓内写入仍只有本件；配置卷、代码、`.env.example`、示例件、`deploy.env`、README **均未改一处**；L2／L3／L4 的既有用法保持原样。 |
| v5 | 2026-12-18 14:3x | 业主两层命名裁定落地：新增 §0.3（Hermes Provider＝平台层模型服务商管理／OpenCode Provider＝运行时层模型 API 配置，各自管模型标识·API 地址·密钥，两层独立、都不删除、不再混用），并对全件做逐处归层替换共 **14 处**（§0.2 四层表头与两条正文、§5.0 两处、§5.9 B-01-c、§5.10 两行、§7 步 2、§9 待裁行）。§1／§3／§4 的业主原文按逐字原则未动；`README.md` 未动。标识值是否由 `hermes` 改厂商名仍留在 §9 待裁，本裁不放行任何写卷／改码动作。 |
| v6 | 2026-12-18 17:5x | 按 17:5x 只读复测同步现况：§2 加「现况追加表」（两卷 603 字节／`8695a05b480c87a8`／`models` 含 `gpt-4o-mini`、`/config` 装载同值、容器内代码 `334cffe71ccfd204` ＝ 宿主、四容器死注入 absent、冷启动两键 2／8 在现役可读）；§5.0 表头标注两卷 `api` 现值未分离；§5.2／§5.3 加实施状态更正行；§5.9 六行标状态（B-02-a／B-02-c／B-03-a／B-03-c 已完成，B-02-d／B-03-d 未执行）；§5.10 两行现况更新；§10 实施口径改「部分已执行」。**上一版把「实施＝NOT EXECUTED／六容器仍是 13:1x 那代」写成了全局现况，实为 14:1x 那轮的时点值——14:3x 写卷与 14:39～14:52 合并重建发生在另一会话，本件未及时同步，此处更正。** 本轮（17:5x）自身动作＝只读复测＋本件与台账 §21 的文字更新，配置／卷／容器／代码／Git／测试 各 0 次。 |
| v7 | 2026-12-18 17:5x（同轮续） | 承接 v6 再补三处口径：§10 首条「代码／配置未动一行」按实测作废改写；§10 加「时点限定」条，把 14:1x 那轮的 0 次读数限定到该轮；§9 未核实第 1 项补 17:5x 复测（两卷 `env` 仍只 `OPENAI_API_KEY`，该项仍未验证）。另记一处协作缺陷：台账内我建的指针节与另一执行者的 §19／§20 撞号，已改号为台账 §21 并移至文末，他们的节未动。**本轮 17:5x 自身动作＝只读复测＋文字更新；配置卷、代码、容器、环境变量、Git、测试执行各 0 次。** |
| v8 基线 | 2026-12-18 18:0x | 业主认可 v7 为**阶段 B 现况基线**并下七项裁定，本件按其归位：§10 加「基线认定」条（禁止再沿用 14:1x 读数）＋状态口径定档＋**N-3／N-4 收敛条**（判 PASS、不再标未实施、不得当未决缺陷重提）；新增 §10.1 **三档汇报口径表**（已落地配置／未验证的厂商接线／未执行的真实请求，逐档给判定证据与当前成员）并把业主第 3 项的三条剩余缺口原文钉在表下；§9 待裁表把「`provider.hermes` 标识值是否更换」改标**独立问题 A**、新增**独立问题 B**（README 与历史台账是否全线统一两层措辞），两行均注明不属本轮已完成事项、不影响基线；§9 原「§16 拟落件是否作废重出」一行改**已收敛**（键名未动、前提未发生）；§0.2 波及面表的「本轮 0 次」限定为「键名改名 0 次」。§9 未核实六项**全部保持 PENDING**，第 1 项补记「不得把 `env` 写法视为已选定」。本轮自身动作＝只读复测＋本件文字更新；配置卷、代码、容器、环境变量、README、Git、测试执行各 0 次。 |
| v9 现行 | 2026-12-18 18:1x | 登记业主四项裁定：新增 §0.4（A／B 落点、影响面、风险的 18:1x 只读取证，含 331 项 provider 列表、内置名占用、库内零迁移、台账未归层 10 行的逐节分布）；§9 独立问题 A 改**已裁暂缓**、独立问题 B 改**已裁口径＝只追加归层注**，两行均转终态；§9 未核实**由六项增为七项**（第 7 项＝自定义端点在新键名下的注册行为，业主明令不得以 331 项列表代证）；§5.10 加**代裁禁令**（实例数与「一家一值／多厂共用一值」不由 A 代裁）；§10 补两项终态口径与本轮写入面。本轮动作＝只读探针＋本件与台账 §21.5 的文字登记；台账侧同步加 §21.5 归层注。另登记两处事实：本行初稿把裁定轮标为「18:2x」，按当轮 `date` 与方案件 mtime（18:13:19）实测超前，已全件改标 18:1x；台账 18:14:00 出现另一执行者并发新建的 §22，本件按指针原则在 §0.4 末段与其建立互指，未复制其内容。`README.md`／`.env.example`／样例件／配置卷／代码／容器／环境变量／Git／测试 **各 0 次**。 |
| v10 实施 | 2026-12-18 18:2x～18:4x | 平台层通用多供应商架构落地登记（业主 18:2x 指令开工第 1＋4／2／3／5／6 层，运行时层 C-8 不代裁不实施）：新增 §5.11（五层逐项落点·判据·状态＋取证读数＋NOT-do 清单）；§9 待裁表增「多供应商契约同步」一行（存量 `tests/test_api.py:37,173,813,1172` 断言旧 `provider` 常量值，待点名）；§10 增本轮写入面条（代码只落工作树，现役未装载；Git 写入／容器重启／配置卷／真实厂商调用／pytest 各 0 次）。本轮新登记并修复缺陷 N-5＝降级链把明文密钥当密文传参（取证与反证在台账 §21.6）。本轮自身动作＝`app/`＋`migrations/` 代码写入（工作树）＋本件与台账 §21.6 文字登记；`README.md`／`.env.example`／配置卷／容器／环境变量／Git／测试执行 **各 0 次**。 |
| v11 收敛 | 2026-12-19 | 按业主 12-19 指令撤除旧待裁、修正完成度表述、建立状态五分口径。**业主指令收录＝分层架构与实施分工已定**：本侧＝Hermes 平台层，另一执行者＝OpenCode 运行时层，Hermes Provider 与 OpenCode Provider **各自保留并分别承担平台侧／运行时侧职责**，**§5.10 的架构选择不再列为待裁事项、不得回抛业主**（18:1x 那句「§5.10 仍待架构选择」在 §5.10 保留为历史裁定，其「仍待」效力已止于 12-19）。**§5.11 措辞更正**＝作废「五层全部落地」式表述，状态列一律限定为**工作树**口径。**新增 §5.11.1**＝五层 ↔ 业主七项平台能力逐层映射，按当轮代码复核分标 已实现／**部分实现**／不属本侧：第 2 层部分实现（`app/providers.py:19,365` 仓内只注册 `openai-chat-completions` 一种适配器）、第 5 层部分实现（12-19 复核 `grep -rn "latency\|cost_usd\|pricing\|price" app/ --include=*.py` **0 命中**）、`capabilities` 与 `runtime_provider_ref` 平台侧**无判据消费点**、第 7 层 Embedding 不属本侧射程。**新增 §10.2 状态五分**（业主第 2 项「状态必须分开记录」，逐档给实测支撑）：① 平台层代码＝工作树已落地未进现役（HEAD 仍 `1931a4a`）；② 仓内测试＝**仍有 8 红，不得标记测试 PASS**（本侧 pytest **0 次**；另侧 §23.9／§23.10 的 86 过／8 红与 95 过／0 红由该执行者在业主点名下跑，本侧未复跑不改口）；③ 真实厂商接线＝未验证，**替身请求不算真实厂商验证**；④ 运行时层＝本轮未执行、归另一执行者；⑤ 文档＝本件 v10→v11 ＋台账 §21.8。§9 待裁表把「B-07 目标架构（运行时实例数与隔离粒度）」改标**已裁定档、不再列待裁**，「多供应商契约同步」行按业主第 2 项写明「不得标测试 PASS／未点名不擅自改测试」。**本轮自身动作＝只改本件文字＋台账 §21.8 纯尾追加**；`app/` 与 `migrations/` 代码、`README.md`、`.env.example`、样例件、`deploy/`、配置卷、容器、环境变量、真实厂商请求、Git 写入、测试执行 **各 0 次**。 |
| v12 测试轮 | 2026-12-19 01:5x | 业主点名「同步存量测试断言并跑一次 pytest，出全套过红读数」的执行登记：**全套＝95 过／0 红／退出码 0**（`.venv/bin/python -m pytest tests -q`，1.85 s，节点分解 26＋25＋17＋13＋7＋6＋1＝95），**测试代码 0 行改动**——同步面已由另一执行者台账 §23.10 落在工作树，无存量红可再同步。运行通道＝仓内 `.venv`（Python 3.12.15／pytest 8.4.2，合 `pyproject.toml:21`），出网前置核查＝仓根 `.env` 仅 3 枚键且无厂商 Token、`tests/conftest.py:3-4` 覆写库址与管理密钥。本行更正三处旧定性（§5.11／§9／§10.2）：`tests/test_api.py:37`／`:176`／`:816`／`:1175` 四处 `openai-compatible` 是**替身载荷**而非断言对象，不会因契约变更而红（§11 v10 行保留为 12-18 当时的登记原文，其定性以本行为准）。新增登记一条缺口＝**本轮新契约在仓内 0 用例**（`fallback`／`provider_attempts`／`attempt_chain`／`model_routes`／`runtime_provider_ref`／`ModelProvider` 词界计数全 0），且应答厂商归因（`app/providers.py:231`）在仓内无约束；补这些用例属新增测试代码，**需另次点名**。第 2 档「8 红」是否撤除**待业主裁**，本件只登记读数未改业主原句。本轮动作＝1 次 pytest＋1 次 `--collect-only`＋只读复核＋本件四处改写＋台账 §21.9 纯尾追加；**测试代码／产品代码／配置卷／容器／环境变量／真实厂商请求／Git 写入 各 0 次**；未做变异反证（需临时改产品件，属未点名面）。 |
| v13 用例轮 | 2026-12-19 02:4x～03:0x | 业主授权「为本轮新契约补仓内用例（厂商表增删改、降级序、provider_attempts 账本、型号路由、运行时桥、应答厂商归因 → 授权）」的执行登记：**测试代码只落四份既有文件**（`tests/test_providers.py`＋14 节点、`tests/test_routing.py`＋20、`tests/test_opencode.py`＋10、`tests/test_api.py`＋10），**产品代码 0 行改动**（`find app migrations -type f -newermt '2026-12-19 02:00'`＝0 文件）。全套 `.venv/bin/python -m pytest tests -q`＝**149 过／0 红／退出码 0**（2.67 s；节点 36＋45＋27＋20＋13＋7＋1＝149），同轮复跑一致（厂商行以 `mvtest_`／`aptest` 前缀唯一化并清理，`./test.db` 留存不影响复现）；原始输出＝`/tmp/pytest_with_new_cases.txt`。反证＝**单一基线变异扫**（`/tmp/redctl_pristine` 副本，非仓内件）：17 项可用变异**全部打红**，两项自身失误已在扫内更正（首版协议目录用例拿 `supported_protocols()` 比对本机同一函数＝恒真尺，改为临时注册第二种适配器后断言目录随注册表变化；账本变异首跑选错节点＝任务载荷那份账本不由 `result["provider_attempts"]` 供值）；日志＝`~/backups/mutation-sweep.20261219-030134.log`。两条实测行为更正登记于台账 §21.10.5＝删除守卫有次序（Agent 引用先返回，故 fallback 引用需独立用例）、无 Token 厂商在 API 侧是 **202＋`status=failed`＋报错点名两列**而非 422 前置拒绝。覆盖面边界见台账 §21.10.8（真实厂商、`capabilities` 消费点、成本／延迟维度、`ENFORCE_MODEL_CATALOG`、第二协议适配器、Embedding 厂商分离、运行时侧消费 `runtime_provider_ref`、厂商管理界面）。本轮动作＝4 份测试件写入＋2 次全套 pytest＋1 次 collect＋变异扫（仅 `/tmp`）＋本件四处改写与台账 §21.10 纯尾追加；**Git 写入／容器／配置卷／环境变量／真实厂商请求 各 0 次**，状态五分第 2 档的业主原句未改（撤除与否归业主）。 |
| v14 标注改写 | 2026-12-19 03:1x | 业主裁定＝**状态五分第 2 档的标注改写为「149 过／0 红，新契约已有仓内用例，真实厂商仍 0 验证」**，台账侧**只追加更正行、不回改 §21.9 原句**。按业主裁定只改被点名的那格，本节第 1／3／4／5 档与 §10.1 三档汇报口径未动；第 2 档内业主 12-19 那句「仍有 8 红」由「照录保留」改为「作废并保留为历史判据」，改写理由＝该判据取自台账 §23.9 的 86 过／8 红＝12-18 时点值，12-19 01:5x 复跑已 95 过／0 红、02:4x～03:0x 补用例后 149 过／0 红（§11 v12／v13 行保留为各自时点登记）。「新契约已有仓内用例」的半径由台账 §21.10.4 六面清单与 §21.10.6 的 17 项变异反证支撑；「真实厂商仍 0 验证」＝第 3 档口径不变、替身不算。本轮动作＝本件两处改写（§10.2 第 2 档标注＋本行）＋台账 §21.10.10 纯尾追加；**测试件／产品代码／配置卷／容器／环境变量／真实厂商请求／Git 写入 各 0 次**，pytest 未重跑（无代码改动）。 |
| v15 依赖对齐与目录单一源 | 2026-12-19 03:4x～03:5x | 业主后续第 1＋2 项执行登记：① 宿主 venv 升到现役镜像同版本（fastapi／starlette／python-multipart／opentelemetry-api 四枚），同名包版本差异归 0，并新建 `requirements-lock.txt` ＋ `Dockerfile` 构建期 `--constraint` 防再漂移（隔离构建 `hermes-lockcheck` 验集合相同后删除标签，现役镜像与容器 0 触碰）；② 容器侧测试证据补齐＝现役 `hermes-oc-api:latest`／Python 3.14.11 内全套 **149 过／0 红／退出码 0**，宿主同码 149 过，唯一警告＝starlette 1.11 的 `StarletteDeprecationWarning`（testclient 弃用提示）；③ 模型目录改单一源＝删掉 `AVAILABLE_MODELS` 这条第二副本，改由 `model_providers` 启用行派生（`app/providers.py:model_catalog_refs`），配置面同步剥键（`docker-compose.yml`／`~/.hermes-oc/deploy.env`／`.env.example`／`README.md`），现网零漂移预测＝派生 11 条与改前准入串集合完全相同。**过渡风险**＝现役仍是改前镜像，只 `up` 不带 `--build` 会让旧代码退回 1 条内置默认目录（见台账 §23.12.7）。本轮动作＝4 份 `app/` 代码件＋3 份配置件＋`README.md`＋本件 §3 行改写与版本行追加；pytest 执行＝宿主 2 次／容器 3 次（容器首 1 红＝探针副本少拷仓根物料，非产品缺陷），目录派生探针宿主 3 遍（前两遍红项均为探针形状自误）＋容器 1 遍，终值 31 项全过；**现役容器重建／镜像重建／Git 写入／真实厂商请求／新增仓内测试用例 各 0 次**；成本／延迟列表（第 3 项）与 Mihomo（第 5 项）本轮 0 动作。 |
| v16 装载轮 | 2026-12-19 04:3x | 业主点名「把 §21.6 那批平台代码装载进现役容器，按两份 compose 件加项目名 hermes-oc 做一次合并重建并出核对读数」的执行登记：**一次合并重建**＝固定口径（`-p hermes-oc` ＋ 两份 `-f` ＋ `--env-file ~/.hermes-oc/deploy.env` ＋ 清华 `--build-arg PIP_INDEX_URL`），build api／worker → `66b83c82fc58`／`138d4648dbaf`（`COPY app ./app` 重算非 CACHED，即 §23.12.7 过渡窗口的解除证据），`up -d --remove-orphans` rc 0、04:34:58.51→04:35:03.60、`migrate` 退出码 0、三网络齐含 `hermes-oc_opencode_agent_2`。核对读数十条见台账 §21.11，其中三条需业主知悉＝① 现役 `model_providers.platform` 的 `models` 由 0 条变 1 条，成因为 `app/providers.py:449-460` 内置行自愈在**读**厂商清单时 `commit()`（本轮唯一一次生产库写入，`tasks` 15 行不变、窗口内新建 0 行）；② 派生目录现役 **11 条**＝§23.12.6 两套独立算法预测逐条命中，13 个 Agent 全在目录内 ⇒ `ENFORCE_MODEL_CATALOG=true` 零漂移；③ 双运行时 `/config` 仍 200 且 `provider.hermes.api` 仍＝`https://api.openai.com/v1`（厂商 `api` 分离未推进，无回归）。不可用窗口约 **5.4 s**（api `Application startup complete` 20:35:04Z），worker 日志 error 行 0，api 命中 4 行均为 logger 名 `uvicorn.error` 的 INFO 行。本件两处改写＝§5.11.1 第 1 行状态列＋§10.2 第 1 档；**Git 写入／配置卷写／口令轮换／真实厂商请求／pytest 各 0 次**（无代码改动，149 过／0 红沿用 03:00 实测）。 |
| v17 收口轮 | 2026-12-19 04:5x | 业主十项收口口径入档＝① 现役装载 PASS ② 合并重建 PASS ③ 派生目录 PASS ④ 仓内测试 PASS（149 过／0 红，本轮不要求重复跑，不代表真实厂商验证）⑤ 真实厂商接线 NOT EXECUTED（保持现状，不启动真实调用）⑥ **生产库读触发写入登记为缺陷 N-6**（后续改为读取不写，本轮那条写入如实保留、不做未经核实的回滚）⑦ **`ENFORCE_MODEL_CATALOG=true` 登记为配置偏离**（只记实际状态与影响，不写成既定配置、不扩为其他配置变更）⑧ OpenCode 运行时层仍归另一执行者 ⑨ 文档 PASS（台账 §21.11／本件 v16 已同步；共写件继续先读现态再做最小差异）⑩ 未执行项照实保留（Git 写入／配置卷写／口令轮换／假密钥清理／真实厂商首轮调用各 0 次）。本件四处改动＝§5.11.1 第 3 行状态列、§5.11「本节点未做的事」中开闸项移出、§9 新增两块（收口登记表＋遗留事项四类归档表）、§10.2 第 1／2／3 档定档；**产品代码／测试代码／配置／容器 各 0 改动**，pytest 0 次。 |
| v18 N-6 修复轮 | 2026-12-19 04:5x～05:0x | 业主点名「修 N-6：把厂商清单读取路径的补种与型号自愈改成不写库，一次性库出反证」的执行登记：**产品代码两份文件已改**＝`app/providers.py`（删读取路径的内置行补种 `_seed_builtin`，新增 `_builtin_view()`／`effective_models()`／`resolve_provider_for_write()`，`resolve_provider()` 与 `list_providers()` 改纯读）与 `app/routes/providers.py`（管理列表 `models` 字段改走 `effective_models`，PATCH 走写路径解析器，GET 单行与 DELETE 保持纯读）；全仓 `@router.get` 处理函数体内的会话写点经 AST 扫描＝**0 处**；`app/providers.py` 仅剩 1 处 `db.add`，位于写路径解析器。**归属与修复状态分开**＝归属已定为「读取不写库、行只在显式管理动作时落库」（PATCH 无行的内置厂商会物化整行，含 `base_url`／`protocol`／代码默认型号；DELETE 无行的内置厂商仍 409 且不对临时对象删除），修复状态＝工作树已落地、**现役未装载**、**仓内测试未跑**；未新增 alembic 迁移件，理由＝把代码默认值再抄一份进表会造出同一事实两个家，与 §23.12.4「厂商表为模型目录唯一源」相反，备选（一次性数据迁移预置四行内置）只登记不实施、待业主裁。**反证＝两棵代码树跑同一支探针，一次性 SQLite 全在仓外**：改前参照取自现役 api 容器 `docker cp`（`7bb0b48f7090682c`，与台账 §23.13.3 第 2 项同值）而非我复写，改后＝工作树，两树 `diff -rq` 只差那两份文件；三格 registry 起始态（零行／内置行型号留空／生产同形）× 四枚读取入口（GET 厂商清单、GET 单行、GET /v1/models、GET /v1/agents/model-providers）＋准入路径，读数＝改前 S1 出现 4 条 `INSERT`、S2 出现 2 条 `UPDATE`＋2 条 `INSERT` 且整库 dump 变化；改后三格读取期间**写语句 0 条、整库 dump 不变、行数不变**；**读数不变性同时取证**＝两棵树的列表 JSON、单行 GET JSON、`/v1/models` 聊天条目、派生目录集合逐格相等且等于比对件里手写的 11 条字面集合（期望值不调用被测函数计算）；S2 存储侧对照＝改前库里被写成 `["gpt-4o-mini"]`，改后保持操作员留的 `[]` 而答复仍出 `platform/gpt-4o-mini`。**尺子有效性**＝改前树在同一支探针下测得出写（非恒绿）、显式 POST 建厂在两棵树都被 `before_cursor_execute` 计数且新连接可读、准入后整库 dump 确实变化（非死探针）、S3 两侧都 0 写入（不误报）；判定合计 **55 项检查／0 红**（`/tmp/n6/compare.log`，rc 0；原始读数 `/tmp/n6/readings.{pre,post}.json`）。**并发协调事实**＝12-19 04:54 另一执行者把 `tests/test_catalog_derive.py` 两个节点同步到「读取不写库」语义（含新节点 `test_reading_the_catalog_never_writes_the_registry`），与本修复同向、我未改该文件；05:00:22 对方对 `app/providers.py` 的一次改动逐行 diff＝仅删一个空行、无语义差异；我在编辑前等哈希稳定、每次编辑后 `grep`＋`sha256sum`＋`py_compile` 复测。**会转红的存量节点只登记未改**＝`tests/test_providers.py:310`（:314 断言读取后库里 `deepseek` 行 `count() == 1`）按新口径应改为不落库；写测试与跑测试各需业主逐次点名，故本轮**测试代码 0 行、pytest 0 次**，149 过／0 红＝03:00 时点值不含本修复，不得称本轮测试 PASS。本件三处改写＝§9 遗留表 N-6 那格改标「修复的现役装载与存量节点同步」、§10.2 第 1 档补 05:0x 起的新差量与 PASS 射程、本行；台账侧纯尾追加 §21.12。**测试代码／配置／迁移件／容器／环境变量／配置卷 各 0 改动，现役重建 0 次，生产库写入 0 次（探针全在 `/tmp` 的一次性 SQLite，postgres 本轮 0 连接），真实厂商请求 0 次，Git 写入 0 次（HEAD 仍 `1931a4a`）**；业主收口第 6 项那条既有写入照旧不回滚，修复后该行也不会再被读取改写。 |
| v19 排期轮 | 2026-12-19 05:1x | 业主指令入档＝「那两份宿主与工作树的分叉先不动，只把 N-6 和 ENFORCE_MODEL_CATALOG 的偏离处置排进下一批，本轮不改代码」。**排期落点在台账 §23.14**（§23.14.3＝N-6 处置的收尾，射程只到装载与现役侧复测，代码一行不动；§23.14.4＝`ENFORCE_MODEL_CATALOG` 偏离二选一，回退 false 或转正为正式配置并补仓内对账件与开关时机断言，两项均含生产配置写入或重启、均需另次点名）。本侧 05:1x 只读起点读数＝现役未装载差量 **3 份**（`app/config.py` `78ac8e855534feae`／`app/providers.py` `7f4230fb98e02ab3`／`app/routes/providers.py` `0ddf27c7bca6f8c0`，其余 25 份 `app/*.py` 宿主＝api 同值），且 `app/providers.py` 在 04:53→05:11 内又变（`ba6625bb6a83c4fe`→`7f4230fb98e02ab3`），故装载前的哈希由执行方当次自测；`ENFORCE_MODEL_CATALOG` 五处读数照旧＝仓内三处关、`~/.hermes-oc/deploy.env:10` 与现役两容器 true，`tools/`／`scripts/`／`.github/` 内引用该键的件 0 个。**两处旧登记的更正**＝① §9 四类归档表把 N-6 与 `ENFORCE_MODEL_CATALOG` 偏离列在「后续阶段事项」，自本行起两项改挂「下一批」（按只追加原则，该表正文与他侧 §10.2 未回改）；② v18 行那句「存量节点 `tests/test_providers.py:310` 只登记未改」为 05:0x 时点值，05:1x 复测该节点已是`test_builtin_provider_resolves_without_writing_a_registry_row` 且断言读取后行数为 0，另 `tests/test_catalog_derive.py`（未跟踪新件）15 节点已含读取不写库那格，故台账 §23.12.9 第 2 项「补目录派生仓内用例」视为已由该件代答。本件写入面＝仅本行纯尾追加（§9／§10.2 等他侧在改的节 0 触碰）；**产品代码／测试代码／迁移件／配置／容器／配置卷／环境变量 各 0 改动，pytest 0 次，生产库写入 0 次，真实厂商请求 0 次，Git 写入 0 次**（HEAD 仍 `1931a4a`）。 |
| v20 同步轮 | 2026-12-19 05:1x | 业主点名「把 `tests/test_providers.py:310` 那个节点按新口径同步，然后跑一次全套 pytest 出过红读数」的执行登记（取证与反证在台账 §21.13）：**测试代码改动面＝1 份文件的 1 个节点＋1 行 import**，节点 `test_builtin_provider_seeds_a_registry_row_on_first_use` 改名 `test_builtin_provider_resolves_without_writing_a_registry_row`，断言由「读后库里 1 行」改为「返回游离视图且读＋commit 后行数零变化」，产品代码 0 行。**全套首跑＝184 过／2 跳／0 红／退出码 0／16.17 s**（节点分解 36＋15＋7＋27＋8＋34＋45＋1＋13＝186，原始输出 `/tmp/n6sync/pytest_full.log`）；2 枚跳过＝`test_phase_b_e2e.py:409`／`:413` 两个真实厂商节点，由 `_skip_reasons` 依「占位 Token＋出网确认门未开」跳过，符合业主「测试不真打厂商」的长期规则，替身请求不计入真实厂商验证。**反证＝两档各读数**：仓外副本控制档该节点 PASS；把 `resolve_provider` 改回「读时 `db.add`＋`db.commit`」后节点红在 `object_session(row) is None`（:326）；再删掉该行仍红在 `count() == rows_before`（:329），证明计数断言非死码。另一次用裸 SQL 造「落库但视图游离」的变异因撞 `model_providers` 的 NOT NULL 列而作废，不作证据。§21.12 的两棵树 55 项探针在对方 05:09 再改 `app/providers.py`（`7f4230fb98e02ab3`）后当轮复跑＝55 项／0 红／rc 0，判定件输出哈希未变。**状态五分本档定档**＝第 1 档工作树已落地、**现役未装载**（api `66b83c82fc58`／worker `138d4648dbaf` 仍是 04:35 那批、含 N-6 行为）；第 2 档改写为「184 过／2 跳／0 红，新契约与 N-6 修复均有仓内用例，真实厂商仍 0 验证」，取代 §21.12 第 6 项那句 03:00 时点的 149 过读数；第 3 档未验证；第 4 档归另一执行者；第 5 档＝台账 §21.13＋本行。N-6 的现役装载与 `ENFORCE_MODEL_CATALOG` 偏离处置仍按另一执行者台账 §23.14 挂「下一批」，本轮 0 动作。本件写入面＝仅本行纯尾追加（§9／§10.2 等他侧在改的节 0 触碰）；**产品代码／迁移件／配置／配置卷／环境变量／容器 各 0 改动，生产库写入 0 次，真实厂商请求 0 次，Git 写入 0 次**（HEAD 仍 `1931a4a`）。 |
| v21 批量执行轮（第二协议适配器／能力闸门消费／前端厂商管理区／三份部署件） | 2026-12-19 05:1x～05:2x | 业主令＝把上一轮分组结论原样引回后「**全部执行**」，并追加边界「**所有内容现在本地服务器验证，需要上正式服务器的等本地验证以后再开始**」。本批＝主会话并行派四个后台子代理（后端适配器／ECS 覆盖件／依赖与新测试／前端厂商管理区）后由主会话整合复测。落工作树＝① `anthropic-messages` 第二协议适配器（`app/providers.py:22,416-653`，注册 `:653`；版本头取厂商 SDK 2.0.0 默认常量 `2026-10-21`，早先 `2026-12-01` 与「业主导入」两处误记已更正）；② `capabilities` 变行为（闸门 `:132-151`、调用点 `:1000-1001,1021-1022,1042-1043`、降级链 `skipped` `:918-929`）＋协议清单单一源 `app/routes/providers.py:97-100`；③ `MODEL_DEFAULT_MAX_TOKENS` 三处接线（`docker-compose.yml:75,131`、`.env.example:57`、消费点 `app/providers.py:455`）；④ 前端厂商管理区 `web/src/main.jsx:58-73,414-604,1096`（`npm run build` 重过＝179.20 kB／gzip 57.84 kB／682 ms）并按新后端行为更正 `capabilities`／`base_url` 两条说明；⑤ 部署件＝`.github/workflows/image.yml` 依裁定 ① 收敛为 91 行单作业（非注释行 vercel／id-token／VERCEL_ORG_ID 命中 0）、`ci.yml:60` 追加 ECS 第三份渲染、`deploy/docker-compose.ecs.yml` 复用并重新渲染取证、新增 `deploy/ecs.env.example`（81 行，孤儿键 0＋植入反证）与 `deploy/nginx-hermes.conf.example`（91 行，`nginx -t` 未执行＝本机无该二进制）。实测＝全套 **184 过／2 跳／0 红／退出码 0（16.25 s，收集 186 节点）**，与另一执行者 §21.13 的 05:13 那次同值；本侧早先汇报出现的「189 过」为主会话手打误值，本行按实测归位。现役与生产＝本批对 `hermes-oc` 栈 **0 写操作**，实测容器内 `app/providers.py` `7bb0b48f7090682c` ≠ 宿主 `7f4230fb98e02ab3`、容器内 `anthropic-messages` 命中 **0**、容器内 `Settings` 无 `model_default_max_tokens` 属性 ⇒ 本批后端改动**现役未装载**；容器内 `app/opencode.py` 与宿主同值 ⇒ `runtime_provider_ref` 平台侧消费已在现役，故 §5.11.1 第 2 条与本行分档记录。另登记两处配置偏离＝`WEBHOOK_ALLOW_PRIVATE_NETWORKS`／`OPENCODE_TURN_TIMEOUT_SECONDS` 在三份 compose 件内 **0 转发位**，写 env 无效、现役取代码默认（false／240）。未执行＝Git 写入、真实厂商请求、Actions 远端首跑、ghcr 推送、镜像构建、ECS 操作、Vercel 发布、`nginx -t`、现役重启、配置卷写、生产库写、密钥投递，各 **0 次**。逐层状态改写见 §5.11.1 第 2 行与其 05:1x 追加段，取证全文见台账 §21.14。另加一项＝⑥ 看板快照刷新：重跑 `site-progress/tools/extract_docs.py` 时发现该件按绝对行号认表、源件一追加就错位（19 类里 6 类静默消失、条目 170→125 而脚本不报错），已改为「章节标题＋表头单元格」双条件认表并在 `/tmp/anchorctl` 隔离副本做打断式反证（对应类目各 -3／-7 条），修好后当轮实测 171 条／19 类／纳入 17 表／排除 48 表，`node --check` 两件通过、chrome-headless-shell 渲染非空且控制台 0 行；常设回归序列「清空筛选→重原 chip」与窄屏像素级复核仍**未执行**（本机无 playwright Node 模块），看板未发布。 **05:30:28 追加更正（本行写完后一分钟）**＝并发方 05:29:31 的一次重建已把本批后端改动装载进现役：容器内 `app/providers.py` `7f4230fb98e02ab3`＝宿主同值、`anthropic-messages` 命中 1、容器内 `Settings` 有 `model_default_max_tokens 4096`、进程内清单端点回两协议；**该次重建本侧 0 动作**，本行上文「现役未装载」的三处读数（运行 44 分钟／容器内哈希 `7bb0b48f7090682c`／`anthropic-messages` 0）全部作废为时点值，只读复测取证见台账 §21.14 第 13 档；真实厂商首轮与按能力拒绝的现役调用记录仍未验证。**05:55 追加（装载后复跑读数）**＝业主点名重跑全套 pytest，本侧五次读数入账（台账 §21.17 第 2 档）：05:44 与 05:45 两次 184 过／2 跳／0 红；05:49 那次同为 184／2／0 但运行期两份件被并发改写＝撕裂读数不作依据；05:50:39 稳定树（运行前后树指纹同值）**1 红／183 过／2 跳**，红点＝删除守卫用例里 `platform/gpt-4.1` 被目录闸门 422 拒，直接因＝05:49:01 `ENFORCE_MODEL_CATALOG` 四处仓内默认同批改 true（对方号 4 的 B 路落地），05:51:35 该断言同步后 05:53:39 稳定树复跑回到 **184 过／2 跳／0 红／退出码 0**；能力闸门另做隔离副本反证，摘闸门后精确 2 红（首轮因副本缺 compose 件出过 1 假红，已补齐复跑）。装载面对撞＝05:47 宿主 `app/` 28 份件与现役逐枚相等，05:54:23 复测已有 5 份不等 ⇒ 本行上文「现役已装载」的效力止于 05:49，B 路默认值与多分隔型号解析仍只在树内、待下一次计划内重建；本行所有 pytest 读数均为宿主树直跑，非容器内跑。 |
| v22 N-6 现役装载轮 | 2026-12-19 05:2x～05:3x | 业主点名「做 N-6 的现役装载：按固定口径做一次合并重建，并出装载后的核对读数」的执行登记（取证全在台账 §21.15）：**一次合并重建已执行**＝固定口径（`-p hermes-oc` ＋ 主 compose ＋ `deploy/docker-compose.agent2.example.yml` ＋ `--env-file ~/.hermes-oc/deploy.env` ＋ 清华 `--build-arg PIP_INDEX_URL`），build 27 s／`up -d --remove-orphans` 5.8 s 均退出码 0，镜像 api `41bbe5c8dcbb`／worker `a3f4d0a1aef6`，容器 api `5f86df46efc9`／worker `2569b73888df`，`migrate` 退出码 0、alembic head 仍 `20261218_012`，两容器网络含 `hermes-oc_opencode_agent_2`，不可用窗口上界约 **7.4 s**，api 日志 error／traceback 行 0、worker `celery ready`。**装载核对＝28 份 `app/*.py` 按路径逐枚哈希，宿主＝api＝worker 全相等**（05:33:25 复测仍无新差量）；点名的三件 `providers.py`／`routes/providers.py`／`config.py` 同值。首版 `find \| sort` 的 12 行差是 GNU 与 BusyBox 排序规则不同造成的假差，改 `LC_ALL=C` 按路径对齐后归零。**N-6 现役侧判定＝读取不写库**＝9 次只读入口打完后，含时间戳列的表内容 md5 读前＝读后、行数 6 不变、`pg_stat_user_tables` 四表 `ins/upd/del` 零增量；尺子非恒零由同组计数器的历史写入值（`model_providers ins=6 upd=1`／`agents ins=2 upd=10 del=2`／`tasks ins=1 upd=2`）支持。**两处自误当轮更正**＝① 探针写 `${OPENCODE_CONFIG_CONTENT:-present}` 在未设时反印 `present`，改用 `[ -n "${VAR+set}" ]` 复测后四容器均 key-absent；② 拿 `agents.model` 的裸型号名与 `vendor/model` 串比对，误判「2 个 Agent 不在目录内」，改按 `model_provider`＋`model` 组键复测后为 0 条越界。**现况差量说明**＝现役厂商行已由 4 → 6（`amd-tokenfactory`／`openrouter`，12-19 05:1x 另一执行者的管理动作），派生目录 11 条 → 16 条聊天＋1 条 Embedding（`/v1/models` 17 条），13 个 Agent 全在目录内 ⇒ `ENFORCE_MODEL_CATALOG=true` 零准入回归；双运行时 `/config` 仍 200 且厂商 `api` 未分离。**状态五分本档定档**＝第 1 档改「现役已装载」，§21.13 第 7 项与 §10.2 第 1 档那句「现役未装载」的效力止于 05:29；余四档未动（第 2 档沿用 05:13 的 184 过／2 跳／0 红，装载后 pytest 0 次；第 3 档真实厂商仍 0 验证；第 4 档归另一执行者；第 5 档＝台账 §21.15＋本行）。**现役侧未测面照实登记**＝无行内置厂商的读取形状在现役数据下不可达、写路径物化未触发、真实厂商首轮调用未做。本轮动作＝build 1 次＋`up` 1 次＋只读核对＋本件与台账纯尾追加；**产品代码／测试代码／迁移件／配置件／配置卷／环境变量 各 0 改动，pytest 0 次，生产库写入 0 次（库侧只跑 SELECT 与统计视图），口令轮换 0 次、假密钥清理 0 次（业主裁定照旧），真实厂商请求 0 次，Git 写入 0 次**（HEAD 仍 `1931a4a`）。`ENFORCE_MODEL_CATALOG` 偏离仍按台账 §23.14.4 挂下一批由业主二选一。 |
| v23 目录校验档位转正＋仓内仓外对账件 | 2026-12-19 05:4x～05:5x | 业主点名「处置 `ENFORCE_MODEL_CATALOG` 的配置偏离，先按一项五段件把两个选项各自的改动面、风险和回退法列清楚再动」的执行登记（取证与反证在台账 §21.16）：**五段件先出、后动手**，键位实测六处声明（`app/config.py:49`、`docker-compose.yml:85` api 与 `:142` worker 两个转发位、`.env.example:75`、`deploy/ecs.env.example:68`、仓外 `~/.hermes-oc/deploy.env:10`）＋三处消费＋六处测试引用，并纠正另一执行者 §23.14.2 那句「仓内三处默认全为关」——ECS 模板一直写 true，仓内本就自相矛盾。裁定＝选项二（把 true 转为仓内正式默认）：选项一需 1 处仓外写＋1 次重启＋1 次生产写入验证共三项生产动作且偏离只换方向，选项二生产动作 0。**号 4（四处默认改 true）由他侧于 05:49:01～05:49:16 先行落地、作者未证**（本侧对这四个值 0 写入，05:48:41 的 false 态哈希已留档）。影响面＝仓外完整树两把尺：基线 184 过／2 跳／0 红，只翻代码默认的副本 183 过／**1 红**／2 跳，红在 `tests/test_api.py::test_vendor_in_use_cannot_be_deleted_until_agents_release_it`，因该节点用目录外的 `platform/gpt-4.1` 换厂商＝闸门按应然拒绝关档载荷。**号 5 对账件已落**＝新建 `scripts/check_catalog_gate.py`（102 行／`b34d7b1083ff4c0e`／仅标准库）挂在既有 CI 作业 `compose-config`（`.github/workflows/ci.yml:61-65`），期望值写死不由 `settings` 反推；反证六格单侧改全部 rc 1（代码默认／compose 单侧／`.env.example`／ECS 模板／非规范写法／仓外 env 副本），控制档与「无仓外件」形状 rc 0，原始件留 `/tmp/envgate/`。「目录开关时机」那格按 §23.14.6 判定**不新建断言**，由 `tests/test_catalog_derive.py:42/:275/:309/:332` 代答；本轮改为同步 `tests/test_api.py:1541` 载荷使「改 Agent 厂商」这条开档路径继续被测。本侧写入＝5 件（1 新建＋4 修改），**产品逻辑 0 行**、`app/` 0 写。**状态五分**＝第 1 档工作树已落地（默认值他侧改、对账件本侧加）、现役未装载照旧（容器内 `app/config.py` 仍是改前 false 版，只在无 env 文件裸跑容器时显效，并入下一次计划内重建）；第 2 档＝**184 过／2 跳／0 红／退出码 0／29.78 s（05:52 实测）**，取代 05:13 那次读数；第 3 档真实厂商仍 0 验证；第 4 档归另一执行者；第 5 档＝台账 §21.16＋本行。**偏离判定**＝仓内六处与仓外真值现已同值且由对账件锁住，本项配置偏离就此收敛；剩余差量只有现役容器代码副本。**未执行**＝生产配置写入 0 次（仓外 env 只用 `/tmp` 副本反证）、容器重建／重启 0 次、迁移件 0 份、配置卷 0 写、生产库写入 0 次、口令轮换 0 次、假密钥清理 0 次、真实厂商请求 0 次、Git 写入 0 次（HEAD 仍 `1931a4a`）、CI 远端首跑 0 次（Actions 从未跑过，本步只在本地重放）。一处流程自误＝`ci.yml` 先写后补 0444 副本，已当场补 HEAD 态与「去掉本步」的写前态两份还原件。 |
| v24 号 6 的 B 路装载轮（现役默认已在跑＋该值可由仓内推出） | 2026-12-19 05:5x | 业主点名「做号 6 的 B 路装载：按固定口径做一次合并重建，把转正后的默认带进现役并出装载后核对读数」的执行登记（取证全在台账 §21.18）：**先说清一件事**＝现役在 05:55:43～05:55:48 已被并发方重建过一批（容器 api `df7c8acfd2d0`／worker `95983ed11763`，镜像 api `6720879cf551`／worker `562f7168925a`），我按固定口径跑的那次 build＝**0.75 s、15 步全 CACHED、镜像 ID 未变**，`up -d --remove-orphans` 2.3 s／退出码 0 且 api／worker 均报 Running（无 Recreated）⇒ **本轮停机 0 s、recreate 0 次**，只有 migrate 重跑 Exited (0)；**不谎称镜像是我这批建的**，要一次真正无缓存的干净重建（约 3～5 分钟＋约 7 s 停机）需另次点名。号 6 两条出口判据均命中＝① 现役进程内 `settings.enforce_model_catalog` api／worker 都 True（容器环境变量亦 true）；② **该值已可由仓内推出**＝去掉 `--env-file` 并 `env -u ENFORCE_MODEL_CATALOG` 后渲染 `docker compose config`，api／worker 两段各出 `ENFORCE_MODEL_CATALOG: "true"`，且在两台容器内 pop 掉该环境变量后新实例化 `Settings()` 仍 True ⇒ 现役那份代码默认本身即开，不再靠仓外 env 兜。至此 §23.14.6 号 4＋号 6 两格在现役侧闭合。装载核对＝28 份 `app/*.py` 三方逐枚对撞，点名的 `config.py`／`providers.py`／`routes/agents.py` 同值，**唯一差量＝`app/opencode.py`**（宿主 `6d2d5bce247ae030` vs 现役 `d4149988c411fe30`，05:57 窗口内并发方又改的那份，属运行时层，本侧不为其追加重建，随下一次计划内重建闭合）。非回归＝`/health` 200、9 次只读入口全 200、`/v1/models` `enforced=true`／17 条（5 available＋12 not_configured）、13 Agent 组键复测越界 **0**、两容器三张网含 `hermes-oc_opencode_agent_2`、死注入四台 key-absent、双运行时 `/config` 200 且 `api` 未分离、alembic 仍 `20261218_012`、ERROR 级日志与 traceback 各 0 行。**N-6 在新镜像上复测＝读取不写库**（表内容 md5 读前＝读后 `42aba4ddd7d7e2a4…`、`pg_stat_user_tables` 四表零增量，计数器历史值证尺非恒零）。**四处自误当轮更正**＝`&&` 链把 build 连带跳过而链尾 `;` 的 up 仍执行、`docker exec` 少 `-i` 使 stdin 的 SQL 送不进去（首轮 T1 读数为空）、`psql` 两条语句写法（`models::text`、`group by 1`）、`grep -ciE error` 把日志字段 `uvicorn.error` 误计成 4 行假红。**状态五分**＝第 1 档现役已装载（27／28 份同值）、第 2 档沿用 05:52 的 184 过／2 跳／0 红（本轮 0 代码改动故 pytest 0 次）、第 3 档真实厂商仍 0 验证、第 4 档归另一执行者、第 5 档＝台账 §21.18＋本行。**未执行**＝产品／测试代码 0 行、pytest 0 次、迁移件 0 份、生产配置写入 0 次、容器 recreate 0 次、配置卷 0 写、生产库写入 0 次、口令轮换 0 次、假密钥清理 0 次、真实厂商请求 0 次、Git 写入 0 次（HEAD 仍 `1931a4a`）。`ENFORCE_MODEL_CATALOG` 偏离至此在仓内、现役、对账件三侧一致，不再列为待处置。 |
| v25 B 路四格推进轮（号 4 默认转正＋号 5 对账收敛＋号 6 合并重建＋号 7 装载后回归） | 2026-12-19 05:4x～06:0x | 业主 05:4x 令＝后续不再逐格点名、N-6 判 PASS 不重复执行、B 路为当前推荐方向、号 4／5／6／7 按既定依赖关系推进、号 8 保持不执行、`APP_NAME` 列独立问题。取证与反证全文＝台账 §23.15 与 §23.15.1。**号 4 已落**＝四处仓内默认同批改 true（`app/config.py:49` `78ac8e855534feae`→`0f35b81402b4d6be`；`docker-compose.yml:85`/`:142` `ba9f71b5d9ff9b07`→`b761a45fdcd3bbd8`；`.env.example:76` `f991afb74c7717be`→`bda3d51a773947dc`；`README.md:85` 那句「默认只展示不拦截」重写为「默认即准入闸」），`deploy/ecs.env.example:68` 原本已 true 未动，产品逻辑 0 行。**号 5 收敛为一把尺**＝本侧先写的 `scripts/check_config_parity.py` 与对方 05:51 落的 `scripts/check_catalog_gate.py` 同职责，已删除自建件（残留 0、仓内 0 引用），容器进程内那一比对面改用一次性 `docker exec` 取；本侧对对方件另做四格单侧反证（只改代码默认／只改 compose 第二个转发位／只删 `.env.example` 那行／仓外件指向 `/tmp` 假值副本）全部退出码 1，基线档退出码 0，原始件留 `/tmp/redctl/gate/`。**号 6 装载已执行**＝固定口径 build 28 s（05:55:17→05:55:45，镜像 api `6720879cf55165e6`／worker `562f7168925a539b`）＋`up -d --remove-orphans` 6 s，不可用窗口约 6 s；装载后 28 份 `app/*.py` 按 `LC_ALL=C` 路径对齐三方逐枚同值（总清单指纹 `c7312d5ba14ba688`）、现役 `config.py:49` 由装载前 False 变 True、`/health` 200、三网络含 `hermes-oc_opencode_agent_2`、`/v1/models` 17 条（聊天 16＋Embedding 1）且 `enforced=true`、13 个 Agent 全在目录内、双运行时 `/config` 200 未回归。**号 7 装载后回归**＝稳定树（连续 98 s 无写入后起跑、运行前后逐件哈希同值 `330d0ebf05e2181b`）**184 过／2 跳／0 红／退出码 0／22.25 s**，该树与装载进现役的件逐枚同值，故读数适用于现役代次；号 4 翻默认曾打出的那一格红（删除守卫用例载荷 `platform/gpt-4.1`）由对方 05:51:35 同步断言消除，本侧 0 改测试件。**N-6 现役侧复测（装载后）**＝6 次只读入口前后表内容同值、`pg_stat_user_tables` 的 `model_providers` 计数 `6/1/0` 零增量。**两处本侧自误当轮登记**＝装载前那次「差 9 份」是宿主 UTF-8 排序与容器 C 排序错位的假差量；同名容器清单件被装载后复测覆盖，装载前真实差量份数不可重取（只保留 False／True 的直接读数）。**与对方 §21.18 的关系**＝对方 05:57:22 那次 build 全 CACHED、镜像 ID 未变，双方对「装载成果归 05:55 这批」与 `app/opencode.py` 那份差量（宿主 `6d2d5bce247ae030`／现役 `d4149988c411fe30`）互认。**状态五分本档定档**＝第 1 档 现役已装载（27／28 份同值，唯一差量属运行时层，随下一次计划内重建闭合，本侧不追加重建）；第 2 档 **184 过／2 跳／0 红／退出码 0，新契约与 N-6 修复均有仓内用例，真实厂商仍 0 验证**；第 3 档 真实厂商接线未验证、替身不算；第 4 档 归另一执行者；第 5 档 台账 §23.15／§23.15.1＋本行。**未执行**＝号 8 现役侧写路径物化（业主裁不执行）、产品代码 0 行、测试代码 0 行、迁移件 0 份、配置卷 0 写、仓外 `~/.hermes-oc/deploy.env` 0 改、生产库写入 0 次、口令轮换 0 次、假密钥清理 0 次、真实厂商请求 0 次、持续集成远端首跑 0 次、Git 写入 0 次（HEAD 仍 `1931a4a`）。 |
| v26 一次性收口轮（合并重建装载＋现役读取不写库复测＋解析补测＋看板窄屏闭环） | 2026-12-19 06:0x～06:1x | 业主令「不能一次性做完吗」＝本轮不再逐项点名，把装载与本地验证一次做完。执行登记＝① 固定口径合并重建已执行（build 06:04:49→06:05:17 rc 0、up 06:05:23→06:05:29 rc 0、新镜像代 api `eda2d4e3ed38`／worker `fef1f06816b5`、停机窗口约 5.6 s）② 装载面 28 份 `app/*.py` 宿主＝api＝worker 逐枚相等，06:16:47 复测新增 1 份差量 `app/routes/agents.py`＝并发方装载后所改、本侧 0 动作、并入下一次计划内重建 ③ 现役侧「读取不写库」复测 PASS（五条读路径全 200，`model_providers` md5 与三张表 `pg_stat` 写计数器零增量）④ 双运行时 `/config` 仍 `hermes`＋`api=https://api.openai.com/v1`＋`models=['gpt-4.1','gpt-4o-mini']`，`/provider` `all=331`／`connected=3` ⑤ 补测 `tests/test_model_ref.py` 12 节点＋`tests/test_opencode.py` 两处同步，改前副本反证 4 红 ⑥ 全套 pytest 三次＝197／197／204 过，两跳同源三条件门，退出码均 0（宿主树直跑）⑦ 看板窄屏闭环＝修复前 390 出血 25 px、320 出血 95 px，修复后四档（1440／880／390／320）出血 0、裁切 0、重叠 0、控制台错误 0，常设回归序列 4／4 PASS，一次读数因 Chrome 样式表缓存无效已作废重测。**状态五分（本行读数取代 §10.2 的 03:5x～05:1x 时点值，其余档不得互推）**＝第 1 档平台层代码 **现役已装载**（装载代次 06:05，现役另落后 `app/routes/agents.py` 1 份）；第 2 档仓内测试 **204 过／2 跳／0 红／退出码 0**（含解析器单元 12 节点与并发方绑定链路 7 节点，真实厂商仍 0 验证）；第 3 档真实厂商接线 **NOT EXECUTED**（保持现状不启动，替身不算）；第 4 档运行时层 **归另一执行者**，本侧只出读数；第 5 档文档＝台账 §21.20 纯尾追加＋本行，看板快照重跑。取证与反证明细见台账 §21.20 第 1～9 档。 |
| v27 覆盖定界轮 | 2026-12-19 06:1x～06:3x | 业主令＝先做后台管理覆盖范围定界，**暂不进入公网发布方案**、不扩展后台页面、不重复检查已判通过的厂商管理功能。本侧写入面＝本件新增 §12《后台管理覆盖范围裁定表》（§12.1 业主裁定五条原文收录／§12.2 十一行定界表／§12.3 唯一待裁项＝租户管理是否进后台／§12.4 公网发布的安全前置条件／§12.5 已完成但缺证据项／§12.6 写入面与未执行清单）。本轮取证全部只读＝管理面接口 15 条与前端 13 个调用端点逐条对撞、代码内四串成本延迟字面检索 0 命中、审计事件归因字段取值链、部署示例件与组合件的管理面暴露位、宿主与现役 28 份代码逐枚哈希对撞（装载代次 06:05，06:37:24 复测差量 1 份 `app/routes/agents.py`＝§11 v26 行已登记的并发方改动）。代码／配置／容器／页面／数据库／版本库写入／测试执行／真实厂商请求各 **0 次**。 |
| v28 租户管理纳入轮 | 2026-12-19 07:0x | 业主裁定＝《后台管理覆盖范围裁定表》交付通过，租户管理 4 条接口纳入后台必需范围（裁定依据四条＋六项功能范围＋其他事项七条＋下一步，逐字收录见 §12.7）。本侧写入面＝§1 需求表补 B-09 行、§12.2 第 2 行与 §12.3 标题回填结论、§11 本行、末尾新增 §12.7 登记节。为写落点复核的后端事实＝`app/routes/admin.py:44/71/87/121` 四条接口、`app/schemas.py:16-19/22-27/30-33` 三个模型、`app/auth.py:47-52/56-62` 停用后两条访问路径的返回值。**业主明确本次裁定不等于代码实施授权，也不改变公网发布边界**；本轮代码／前端页面／配置／容器与镜像／数据库／版本库写入／测试执行／真实厂商请求各 **0 次**，`agents.py` 现役差量按业主口径只记现况、不据此安排工作。 |
| v29 真实厂商首轮业务调用轮（第 3 档由 NOT EXECUTED 改判已执行） | 2026-12-19 07:2x | 业主指令＝把状态五分第 3 档那格从 NOT EXECUTED 推进为执行，约束＝用最小流量 token。取证与反证全文＝台账 §21.22。**选线依据**＝`model_providers` 六行只有两行带密钥且都名带「free quota line」，其中 `amd-tokenfactory`（密文 164／明文 51／前缀 `rc-`／非 `fake`）有 5 个启用 Agent 可直接绑，`openrouter`（密文 184／明文 73／前缀 `sk-`）0 个 Agent 绑定；`openai` 线除无密钥外容器内解析仍被污染。**出站身份**＝安全传输层证书 `CN=*.amd.com.cn`（DigiCert），匿名 `GET /radeon/api/v1/models` 得 401 `Login required`，对照 `openrouter.ai` 证书 `CN=openrouter.ai` 且公开 models 接口 200。 **唯一一次拨号＝全链路而非探针**＝07:23:06.391 `POST /v1/tasks`（Agent `979f16f8-173a-40f8-b36b-fee933636652`、租户 `f4ae417d-…`、`mode=async`、`route=assistant`、`model_tier=standard`、提示词一行、沿用 Agent 自带 `max_tokens=256`）→ API 202／`status=queued`（任务 `bf95878d-102e-4608-8a63-852e12e05485`）→ Redis → Celery worker → 厂商 HTTP 200 → **succeeded**；读数＝`output="ping"`、`provider="amd-tokenfactory"`、`provider_attempts` 单条 succeeded、`metrics={attempt:1,duration_ms:959}`、用量 26／13／39（含 reasoning 11）、`usage.cost=7.28e-06`、`config_snapshot.model_api_key_encrypted=null`⇒用的是厂商行密钥；厂商回显型号为 `self-dploy/GLM-5.3-Flash`（自家前缀，与请求名不同形，目录对账按请求名不受影响）。**真实调用下的 N-6 复测**＝`model_providers` 行数与含密文列指纹 `00634afd5e7ae697…` 前后同值、计数仍 `6/1/0` 零增量，`memory_entries` 仍 `2/0/0`；`tasks` 由 16 行／`c6d699d96093b0e9…` 变 17 行／`2a0f3b15dd770daf…`、计数 `1/2/0`→`2/4/0`＝**本轮生产库写入即这一行任务＋2 次状态更新**，属指令必然组成，如实保留。**状态五分本档定档**＝第 3 档改为「已执行，Chat Completions 协议现役侧已有一条真实厂商应答」；第 1／2／4 档未动（沿用 §21.20 与 v26 行）；第 5 档＝台账 §21.22＋本行＋§10.2 第 3 档行改写。档位间不得互推：本档不改变测试读数，也不构成 OpenRouter 线或 Messages 协议的验证。**未覆盖四件**＝见 §21.22 第 8 档。**一处他节过时读数**＝§12.5 第 4 行那句「厂商侧 0 次拨号／Owner 已裁保持不启动」自本轮起不再成立，该节属另一执行者编辑面，本侧只登记不代改。**未执行**＝产品代码 0 行、测试代码 0 行、pytest 0 次（无代码改动，沿用 204 过／2 跳／0 红）、容器重建与重启 0 次、迁移件 0 份、配置卷 0 写、仓外 `deploy.env` 0 改、口令轮换 0 次、假密钥清理 0 次、Git 写入 0 次（HEAD 仍 `1931a4a`）、公网操作 0 次；真实厂商请求 **1 次**（另 2 次无凭据否证请求不产生用量）。 |
| v30 AMD 免费线异步全链路的仓内用例轮 | 2026-12-19 07:3x | 业主令「把这条链路补成仓内用例，覆盖 AMD 免费线的异步全链路」＝台账 §21.22 第 10 档那条后续事项到齐。唯一改动的仓库文件＝`tests/test_phase_b_e2e.py`（414→561 行，版本库里是未跟踪新件、无历史版本可比对，故本轮未报改前哈希），新增三枚节点＝默认跑的替身异步链（`mode=async`→派发拦截一次→异步任务队列 worker 入口 `execute_task_by_id`→succeeded，钉住多段路径前缀 `/radeon/api/v1`、带点与大写的型号名 `GLM-5.3-Flash`、厂商回显别名 `self-dploy/GLM-5.3-Flash` 与账本记请求名这组差异、厂商表指纹前后同值）＋配对红形状（替身 500→failed）＋三闸门控的真实线节点（缺省跳过，现役密钥不入仓）。执行读数＝按点名选择 `-k "amd"` **2 过／1 跳／0 红／退出码 0／2.30 秒**，另不执行的收集件 11 枚节点收集成功（改前 8 枚）；**全套 pytest 与该件其余 8 枚节点未执行 ⇒ 状态五分第 2 档读数不因本轮改写，新节点不得算进既有节点数**。四格反证全部在 `/tmp` 副本上做且各红在目标断言（别名／路径前缀／N-6 那把尺／worker 入口），一处本侧尺子自误已登记＝首遍锚点命中文件内前一处同字面量行导致假通过，改按函数体切段后重做变红。同轮更正 §9 两类归档行的时点值＝「暂不实施」里的真实厂商调用格与「尚未验证」里的首轮业务调用格（原文保留为历史判据）。未执行＝产品代码 0 行、真实厂商请求 0 次、生产库写入 0 次、容器重建与重启 0 次、迁移件 0 份、配置卷 0 写、仓外 `deploy.env` 0 改、Git 写入 0 次（HEAD 仍 `1931a4a`）、CI 远端首跑 0 次。全文＝台账 §21.23 |
| v31 租户管理页面实施轮 | 2026-12-19 07:1x～07:3x | 业主点名实施租户管理页面：新增 §12.8（六项功能落点与状态、52 格页面断言全过、替身接口取证方式、窄屏读数、尺子三遍反证、遗留四类归档）；§1 需求表 B-09 状态格由「未实现」改「已实施（现役未装载）」；§12.7 待实施登记随之闭合。公网发布边界与后端 0 行改动。 |
| v32 真实后端复核轮 | 2026-12-19 08:0x | 业主点名「装载进现役容器＋真实后端复核租户列表与删除保护，不要往真实库建测试租户」。**装载未执行＝前置未成立**：现役无前端发布通道（Dockerfile 无 COPY web、compose 七服务无 web、容器内无 web／dist、后端无 StaticFiles、跨源只放行 5173），两条候选通道与代价见 §12.9 第 2 项待裁。等价验证已交付＝构建产物经本机静态服务打真实后端，40 格断言 39 过／1 红（唯一红为射程外的「OpenCode 运行时」窄屏溢出）；真实库零租户写入（三类写请求计数 0、四类审计事件计数 0、业务表复核前后同值）。本轮代码与配置 0 行改动，容器／镜像／版本库／公网发布各 0 次。 |
| v33 台账「当前验证基线」更正行轮 | 2026-12-19 08:0x | 业主点名「把台账『当前验证基线』那四格陈旧读数按只增不改补更正行」，记入下档。台账写入面＝该节末（原 :79 之后）插 9 行更正块，上方八行原文逐字未动＝`head -n 79 \| cmp` ＋ `tail -n +89 \| cmp` 两把尺机读自证，行数 2262→2271，写前 0444 副本 `~/backups/opencode-checklist.20261219-080344.before-baseline-fix`；脚本起手加「当前件＝写前副本」等值断言防并发覆盖。**补的六格（四格点名＋同节两格）**＝① 「`pytest -q` 69 项通过／第二批后未重跑」→ 台账已入账最新全套＝06:13:01 **204 过／2 跳／0 红／退出码 0**（同日 69→95→149→184→197→204），并写明 204 仍是时点值：07:3x 后各轮自报全套未跑 ⇒ 现况＝未跑，重跑需点名；② Alembic head `20261217_011` → 仓内 `migrations/versions/` 现 12 份、链尾 **`20261218_012`**，同句 `compileall` 本轮 0 复跑故不记现况；③ 「库已应用至 `20261217_011`」→ 08:01 现役库实读 **`20261218_012`**，该行其余格复测**仍成立不改判**＝外键 9 条 `confdeltype` 全 `c`、`uq_tasks_tenant_idempotency` 仍带 `WHERE (idempotency_key IS NOT NULL)`、`public` 8 表；④ 「pytest 未运行／环境缺 pytest／依赖未获批」→ `.venv` 实读 **pytest 8.4.2**、12-18 18:5x 起全套实跑 6 次以上，同轮声明不构成常设放行；⑤ `:77` 的 mock `SoftTimeLimitExceeded`＝缺陷 N-1（12-17 已修＋真机失败路径命中）且「真实供应商密钥未配置」已被 §21.22 推翻——现役 07:23:06 全链路拨通 AMD 免费线 **1 次**（未验面照旧逐条列）；⑥ `:79` 的「离线 7 项」＝12-16 单批口径，`tests/test_opencode.py` 现 26 个 `def test_`。**本件其余节本轮 0 改动**，只此一行；顺带登记同类陈旧读数＝§10.2 第 2 档那句「149 过／0 红」与 §10.1 表末「两家厂商真实请求 0 次」的射程止于各自时点，改写须另次点名。**当轮机读的两把尺**＝`tests/` 11 份 `test_*.py`／172 个 `def test_` 函数（与 pytest 节点数不互推）；现役 api／worker 仍是 06:05:23 那批（`/health` 200、六容器在位）。**未执行**＝产品代码 0 行、测试代码 0 行、pytest **0 次**、迁移件 0 份、容器 0 动作、配置卷 0 写、生产库写入 0 次、真实厂商请求 0 次、仓外 `deploy.env` 0 改、Git 写入 0 次（HEAD `1931a4a`、领先 `origin/hermes-opencode` 2 提交）。 |
| v34 独立静态服务装载轮 | 2026-12-19 08:2x | 业主裁定前端装载走通道 B＝独立静态服务、不改后端代码、不重建后端镜像、公网不开放，并按 §12.9 两条候选收口：新增 `deploy/docker-compose.web.yml`（25 行）与 `deploy/nginx-web.conf`（29 行），`.env.example` 补 `WEB_PORT=5173`（＋3 行），CI 的 `compose-config` 作业增第四份组合校验（＋2 行）；`up -d --no-deps web` 耗时 0.295 秒只新建 web 容器，其余六容器与本机镜像数未变。访问复测 43 格 **42 过／1 红**（唯一的红＝§12.9 已登记、业主裁延后的「OpenCode 运行时」窄屏溢出）；首跑另 1 格红出自本侧尺子，已同轮更正并留四组反证。后端代码 0 行、跨源名单未改、真实库写入 0 条、公网发布 0 处改动。 |
| v36 两个独立入口与授权断开轮 | 2026-12-19 08:5x～09:3x | 业主裁定＝「两个独立 HTML 入口、两个独立页面、共用组件库、共用构建产物、后端双重授权隔离」，B1～B8 八个批次全部落地。写入面＝`app/auth.py` 删掉管理员冒充租户的分支（12 增／21 删，无新增开关）＋前端 20 份文件／2132 行（原 1684 行单文件拆成 admin／tenant／shared 三组，说明页只留两个链接）＋`deploy/nginx-web.conf` 两个入口的目录映射与入口页 `no-store`＋README 四处口径改写。读数＝租户 API 面 23 个认证接口按 `Depends(get_tenant)` 枚举后逐条以管理员 Key 打＝23/23 返回 403，改动前现役镜像同一请求返回 200 且给出该租户 2 行数据（红对照）；六个功能区逐项核对过，写入路径走本机隔离实例，真实库 0 条写入；构建产物三份，跨入口的接口路径与凭据键名互不出现（`v1/admin` 17 次只在管理员产物，`v1/agents` 4 次／`v1/memory` 3 次只在租户产物，`X-Tenant-Id` 与 localStorage 三份产物均 0 次）；四档宽度页面级横向溢出 0，另用逐元素宽度尺查出定义列表术语压列一处并修掉（新增 `dl dt { word-break: break-all; }`，改前副本同尺 3 处命中＝反证）；现役已装载＝api `ce008b6882ab`／worker `0eb428be0952`，`migrate` 退出码 0，容器内 `app/auth.py` 与宿主同值，重启后审计事件 `admin_key_tenant_route_rejected` 3 次／旧事件 0 次。未执行＝`pytest` 0 次、测试代码 0 行、版本库写入 0 次、公网发布 0 处、真实厂商请求 0 次。详见 §12.11 与台账 §21.28。 |
| v37 看板未标注条目处理轮 | 2026-12-19 12:1x | 业主令「49 条未标注全部处理」。两把改动＝① 抽取件 `site-progress/tools/extract_docs.py` 加「第 1 格（编号格）兜底」并把词表补 5 枚（已修／未落地／未开始／部分完成／已首跑），图例同步；② 本件四张表 41 行与台账 §14.3 一行按 12:1x 只读复测补状态词，历史读数逐字未动、只在行尾追「现况」括注。反证三格＝编号格兜底改前红／改后绿、编号格与第 3 格冲突时仍取第 3 格、两处皆无标记仍留未标注。脚本改前后条目对账＝172 条不变、未标注 49→41、10 条改判且全部命中文档原词（含 N-1／N-5 由「收敛」／「已落地」改为本节更早出现的「已修」）。真值出处＝本轮只读探针：两运行时 `OPENAI_API_KEY` 长度 33、两卷 603 字节／`8695a05b480c87a8`、`/config` 两型号齐、宿主与两容器 `app/opencode.py` 同值 `6d2d5bce247ae030`、`opencode_cold_start_retries=2`、库内 13 Agent 两型号分布、`alembic_version`＝`20261219_014`、远端 `d75e8e1`／本地领先 3、`gh` 令牌失效、`api.openai.com` 容器内解析 `199.59.149.244`、ghcr 匿名 401。未执行＝产品代码 0 行、测试代码 0 行、pytest 0 次、容器 0 动作、配置卷 0 写、生产库 0 写入、真实厂商请求 0 次、版本库写入 0 次、公网发布 0 处改动。 |
| v38 看板两组说明段与层筛选修复轮 | 2026-12-19 12:3x～12:5x | 业主令「把『归属层 未标注 149』和『取证轮次 轮次未标注 101』这两组补上谓词说明，改完再复测一次窄屏显示」。写入面＝两份前端件共 14 增／3 删（版本库改动统计命令 `git diff --numstat` 的机读值）＝`site-progress/index.html:49` 与 `:54` 各一枚说明段（沿用页内 `bucket-rule`／`open-rule` 已有样式与位置）、`site-progress/assets/app.js:141-158`（两组芯片的分布结果留成变量＋取空键计数的小函数＋两段说明文案）与 `:168`（下述缺陷修复）。说明里的数字由快照现算，不是写死的字符串。顺带修掉一处缺陷＝点「层未标注 149」改前返回「显示 0 ／ 全部条目 172」，根因＝层筛选谓词只查条目自带的层名列表，空列表恒为假、永远命不中芯片键「（无）」，而轮次那侧本来就做空值回落；改前／改后对撞＝同一枚芯片 0 → 149，具名芯片「两运行时 8」改后仍精确回 8（未放宽成恒真），「清空全部筛选」回 172。窄屏复测（无头 Chrome＝谷歌浏览器无界面模式遥控、真鼠标事件、本机回环静态服务、禁用缓存）＝1440／899／559／390／320 五档同为文档横向溢出 0、渲染条目 172、正文文本框碰撞 0、墨迹撑出所属盒 0、控制台与网络报错 0；层说明数字与芯片逐档相等（149＝149）、轮次相等（101＝101），说明段未截断且盒右缘 312／875／535／366／296 均在各自视口内。派生性反证＝另起一份快照副本清掉 20 条的层名列表与 10 条的取证时刻，重开页面后芯片与说明段同时变 169／111 且两处逐值相等（原值 149＋20、101＋10）。一次作废入账＝变异副本首写把赋值整行吞进文件头注释、换行写成字面量，页面报脚本语法错误，那一遍的 169／111 不成立，修正写入方式后重跑才拿到读数。现值口径（本轮机读，供下一轮对撞）＝条目 172，层未标注 149、轮次未标注 101；具名层标签合计 33 枚分布在 23 条上，单条实测最多 4 枚（渲染处上限 6 枚未触及），故芯片计数求和 182 大于条目总数 172——说明段那句「各标签之和可大于条目总数」即为此设；轮次标签只有两枚（12-18 计 65、12-19 计 6）。台账 §21.20 第 8 项的 171 条是 06:1x 时点值，已被 12:1x 重跑的快照取代，历史行按只增不改未回改。未执行＝后端产品代码 0 行、测试代码 0 行、测试框架 pytest 0 次（执行需点名）、抽取件与快照本轮 0 重跑（说明段在渲染时现算，条目数据未变）、容器 0 动作、配置卷 0 写、生产库 0 写入、真实厂商请求 0 次、版本库写入 0 次（改动全在工作树，只跑只读查询）、公网发布 0 处、Qoder 内置浏览器面板与真机手机浏览器复核 0 次、键盘焦点顺序与「减少动效」偏好复核 0 次、整页长图 0 张；≤390 时页脚口径表仍靠容器横向滚动（实测可滚 178 像素）未改。两份长期档起手复测即发现被并发方改写 ⇒ 按共写件落地＝写前只读副本（权限位 0444）＋现件等值断言＋同目录临时件原子替换＋改后重开读盘。全文＝台账 §21.30 |
| v39 看板快照刷新与窄屏复测轮 | 2026-12-19 13:0x～13:2x | 业主裁「互引读数不回改、只登记照常」并令「重跑抽取件刷新看板快照，再复测一次窄屏显示」。本轮零代码改动，只做派生件重生成与显示复测。抽取件 `site-progress/tools/extract_docs.py` 沿用上一轮版本、本轮 0 改动；重跑三次＝13:04:44、13:19:07、13:26:02，后两次起因＝并发方分别在 13:07 与 13:2x 给台账加了节，落档前须把派生件追平盘面，否则记录与源件自相矛盾。输出＝条目 172／分类 19 恒定，排除表登记 62→63→63，正文 243KB，耗时 0.073 秒；写前只读副本（权限位 0444、落在仓外 `~/backups/`）三枚对应三次重跑，重跑未覆盖旧副本。新鲜度＝终件内嵌两源哈希与落档前对两份源件重算的 SHA-256 前 16 位逐枚等值（方案件与台账两枚都等），本机静态服务回传的派生件与 `assets/app.js` 又与盘上件逐字节相等。刷新对内容的影响＝各次之间条目正文逐字节等值，唯一实质差量是多登记一张排除表（来自并发方 §21.31 的「路由（行内声明值）／PUT 实际送出的串」，3 行，属排除不计入条目），纳入表恒 17 张；相对上一轮那份＝§11 版本记录 37→38 行（即上一轮 v38 行本身）、12 张排除表行号随插入位移、按下标对位零错位。窄屏复测（无头 Chrome＝谷歌浏览器无界面模式遥控、真鼠标事件、本机回环静态服务、禁用缓存，均对终件复跑）＝1440／899／559／390／320 五档同为文档横向溢出 0、渲染条目 172、正文叶节点文本框碰撞 0、墨迹撑出所属盒 0、控制台与网络报错 0；层说明与芯片逐档相等（149＝149）、轮次相等（101＝101），且这两个数另由快照正文直接数得同值（不依赖页面渲染的第二把尺）；说明段未截断，盒右缘 312／875／535／366／296 均在各自视口内。390 档交互回归＝初始 172／按下态 0；点「层未标注 149」→ 显示 149／172 且按下态 1；再点还原 → 172／按下态 0；「清空全部筛选」→ 172；两段说明仍在（207／103 字符）。派生性反证＝把快照副本的 20 条层名列表与 10 条取证时刻清空后重开页面，芯片与说明段同时变 169／111 且两处逐值相等。两桩本侧尺子失误登记＝① 排除表对账首遍按「文件＋表头」建索引，重复表头被折叠，误报「6 张『项／内容』表塌到同一行号」，改按下标对位后才得到「零错位」读数；② 一条命令链以 `&&` 串接时，差异比对工具在无差异时仍返回退出码 1，紧随的条目比对当时并未执行，该格读数由单独重跑取得。未执行＝后端产品代码 0 行、测试代码 0 行、测试框架 pytest 0 次、抽取件 0 改动、容器 0 动作、配置卷 0 写、生产库 0 写入、真实厂商请求 0 次、版本库写入 0 次（刷新后的派生件留在工作树）、公网发布 0 处、真机手机浏览器与 Qoder 内置浏览器面板复核 0 次、键盘焦点顺序／明暗外观／系统「减少动效」偏好复核 0 次；≤390 时页脚口径表仍需横向滚动（未改）。两份长期档持续被并发方改写，本轮落档动作本身也会让上述源哈希成为时点值 ⇒ 下一轮动看板前先重跑抽取件。全文＝台账 §21.33 |
| v40 「省略即保留」现役装载轮 | 2026-12-19 13:2x～13:4x | 业主点名「执行这一次合并重建，把「省略即保留」装进现役，装完复测两容器内的文件哈希与宿主一致」，并对装载前置项裁「改 compose 显式关闸门」。写入面＝`docker-compose.yml` 两处 environment 各插 1 行 `MARKETPLACE_GATE_ENABLED: ${MARKETPLACE_GATE_ENABLED:-false}`（改前 `143a42ba011d674c84cc979bde5b7bd2`／184 行 → 改后 `be8c4987c97c466b9911dffd4182328e`／186 行，写前 0444 副本落仓外），产品代码本批 0 行（那 3 行在此前的版本行已登记）。编排口径按盘面 label 更正＝三份 `-f`（主件＋`deploy/docker-compose.agent2.example.yml`＋`deploy/docker-compose.web.yml`）＋项目名 `hermes-oc`＋仓外 env，两份旧口径作废。变更面实读＝宿主与旧代镜像在 `app/` 下差 15 份文件（含并发线的用量台账与在架目录代码），构建 api `53d3ee3f759d`／worker `0d5ee79df550` 退出码 0、构建阶段 0 停机；首遍逐行 `diff` 因宿主与容器排序规则不同报出 4 处假差，改按文件名建集合后零差。装载＝13:44:51 起、13:44:56 返回 0、`/health` 在 13:45:00 前回 200，窗口 ≤ 9 秒。点名复测＝api 与 worker 内 `app/` 31 份 `.py` 与宿主逐枚等值、双向缺份 0，其中 `/app/app/schemas.py 3c02846a702fc79de66d354206cf267a`与 `/app/app/routes/agents.py e1f4db074711f9c7cf9cde6b86768f94` 与宿主同值；收口后同尺重跑仍 0／0。现役语义证据＝`/openapi.json` 内 `AgentModelProviderUpdate.properties.model_tier` 已是 `anyOf[enum, null]`，两容器 PID 1 环境 `MARKETPLACE_GATE_ENABLED=false`。关闸理由＝闸门默认开（`app/config.py:52`，读点 `app/marketplace.py:562` 在查表前短路），库内 1 枚 `all_tenants` 在架产品 `amd-tokenfactory/GLM-5.3-Flash`被 5 枚启用 Agent 中的 4 枚绑定，开着装载会让三条提交入口在建任务行前 403。一处偏差申报＝第一次 `up -d` 时 `migrate` 沿用旧代镜像（迁移只到 014）退出码 0 而空转，出现约 3 分钟代码新于库的窗口；重建 migrate 后 `alembic_version` 014 → 016，`marketplace_subscriptions`／`quota_policies` 两表建出行数均 0，两份迁移正文只有建表与建索引、0 处 ALTER。未执行＝`pytest` 0 次、测试代码 0 行、现役接口上省略档位的真实 PUT 写入 0 次、配置卷 0 写、真实厂商请求 0 次、版本库写入 0 次、运行时两容器与 `web` 容器 0 动作、密钥 0 次操作、`deploy/docker-compose.ecs.yml` 未同步该行。详见台账 §21.34。 |
| v41 三批修复轮（严重 1～12 落地，业主令「分三批进行全部修复」） | 2026-12-20 00:1x～00:4x | 本侧按三批一次性落地，改动全在工作树。第 1 批计量正确性＝账行补 `charged_product_id`（准入判定所针对的产品，降级应答不再错记厂商）、流式向厂商索要结尾用量帧（新键 `MODEL_STREAM_INCLUDE_USAGE`，默认开）、重复落账改两层幂等（先读该任务有无账行，冲突分支只在确有账行时算成功，其余完整性失败照常记失败）、`execute_task` 与异步任务队列的失败回调都改由 `OPEN_CALL_STATUSES` 判定、库层键＝迁移 `20261220_018`（先去重再建部分唯一索引 `uq_usage_events_task`）加 `app/models.py` 同键声明。第 2 批在途行租约＝状态口径单一源 `OPEN_CALL_STATUSES` 加回收器 `reap_stale_open_calls`（预算由 Celery 时限推导，只在准入路径持行锁处调用，判 `timed_out` 并写审计，不新增状态）。第 3 批鉴权边界与默认值治理＝新建 `app/throttle.py` 按客户端地址分桶的滑动窗口（被拒才盖章、判定与盖章分离、429 带 `Retry-After`、审计只记地址散列）＋四个新键与 compose 四个 api 侧转发位＋28 个 `require_admin` 调用点穿入 `request`＋两处死开关补转发位＋两运行时容器共用 `no-new-privileges`／`mem_limit`／`pids_limit`／`cpus` 一组闸＋`scripts/check_catalog_gate.py` 由单键改八键表驱动对账＋两份环境模板补齐。CI（持续集成）同批＝后端作业加 sqlite／postgres 两档矩阵与 pgvector 服务容器、postgres 档先 `alembic upgrade head`，新建 `tests/test_postgres_paths.py`（5 枚仅 PostgreSQL 生效）、`tests/test_auth_throttle.py`（8 枚）、`tests/test_usage_events.py` 追加 3 枚；`README.md` 同步 8 处。本轮实跑＝`py_compile` 退出码 0、PyYAML 解析三份编排件、`ruff check` 新件全过、旧调用点与键差集复测均为 0。未执行＝pytest 0 次、对账尺 0 次、现役容器与生产库 0 动作、真实厂商 0 次、版本库 0 次（HEAD `0046f4c`）、CI 远端首跑 0 次，故 §10.2 第 2 档的测试读数仍是时点值、不因本轮改写。装载前置与遗留四类＝台账 §21.35 第 7～8 档。 |
| v42 三项只读核查与首次测试／门禁执行轮 | 2026-12-20 00:5x～01:0x | 业主令先补三项只读核查（账本与 Worker 的重复拨号保护、容器隔离是否真变、此前「暂不落盘」裁定的约束范围），再点名执行全量 pytest 与 `scripts/check_catalog_gate.py`。核查结论＝重复拨号有四处闸且真闸在 `app/execution.py:89-95` 的行锁＋状态判定；两支迁移全文只含一句加列与「去重 UPDATE＋部分唯一索引」，现役库 head 仍 `20261219_016`、`usage_events` 10 行、重复 `task_id` **0 组**（业主那条硬前置已由实测满足）；容器隔离**未改变**——两运行时仍是 root 且共享同一宿主目录 rw（该目录 0777），本批三道闸在现役实测 `SecurityOpt=<no value>`／`Memory=0`／`PidsLimit=<no value>`／`NanoCpus=0`＝未装载，租户目录边界只在登记时校验、不按租户隔离；旧裁定原文在 `docs/model-marketplace-plan.md:1217` 四条边界，本批违反其中两条（新增迁移、改 `app/models.py`），另有第三处越界＝018 自行决定「保留最早行」而原文写明保留哪条归业主裁。实跑＝全套 pytest **279 过／8 跳／0 红／68.12 s**、三份新件 18 过／5 跳（5 跳＝本机无 PostgreSQL 引擎）；门禁首跑 **退出码 1／26 条漂移**＝本批把单键尺改八键时引入的假红（覆盖件被当必须逐键声明、代码默认与部署值混为一个期望值），修 `Switch` 增 `code_expected`／`ruled_out` 两字段后 **退出码 0**、`ruff` 全过、四格红对照各红在目标行。未执行＝PostgreSQL 档 5 枚真跑、生产库写入、现役重建、真实厂商、版本库写入（HEAD 仍 `0046f4c`）、持续集成远端首跑。待业主裁定两项＝018 的保留规则、两条边界越界的处置。详见台账 §21.36。 |
| v43 五点裁定落地与五项核查轮 | 2026-12-20 01:1x～01:3x | 按裁定处置迁移与模型约束＝`20261220_018` 移到 `migrations/parked/`（Alembic 不扫，实测 heads 只报 `20261219_017`）、`app/models.py` 撤回本批新增的唯一索引声明（`charged_product_id` 列声明保留）、017 未动、「保留最早行」口径作废并登记；现役库重复分组 0 的只读读数按裁定保留为证据，未为验证去重写库。五项核查＝① 撤掉库层唯一键后代码层幂等：预检＋冲突分支只挡先后重投，不挡同一任务的并发事务，故补写账前对任务行取行锁（只在 PostgreSQL 真发锁语句），并登记残余缺口＝执行闸放行 `running`，同一任务被两进程同时执行仍会多拨厂商一次，需租约化才闭合；② 账本写入与任务终态同一事务边界＝PASS（`app/execution.py:317/:350/:447` 一次提交，落账走保存点）；③ 跨租户工作区隔离出方案（本节 §13 四层），容器与编排件 0 改动；④ `TRUST_FORWARDED_FOR` 实际入口条件＝本机无任何为接口写 `X-Forwarded-For` 的可信来源、现役四鉴权键全 UNSET，而示例反代件用追加语义＋代码取首段＝客户端可自称地址换桶，已改代码取最后一个非空值、示例件改覆盖语义，真实入口链仍 BLOCKED；⑤ PostgreSQL 专项用例保留并把库层索引腿改为 `pg_indexes` 探针条件化，拿到迁移授权后自动生效。读数＝全套 pytest 两次（首跑 278 过／1 红＝未定位的顺序无关偶发红，复跑 **279 过／8 跳／0 红／退出码 0**）、门禁对账脚本退出码 0、改动件 ruff 与 compileall 全过（整仓默认规则 135 条属既有状态）；Git／生产迁移／现役重建／真实厂商 0 次。详见台账 §21.37。 |
| v44 偶发红根因定位轮 | 2026-12-20 01:3x | 业主令「先定位那枚偶发红的根因，别动现役容器和版本库」。结论＝§21.37 第 8 项那枚 `no such table: tasks` 是同一工作树内多个 pytest（Python 测试运行器）会话共用相对路径测试库 `./test.db` 的竞态：`tests/conftest.py:6` 写死该缺省路径、`:19-20` 在会话起点先删表再重建，第二个会话的删表窗口会摘掉正在被查询的表。复现＝仓外 `/tmp/flake_repro/` 私有库单跑该用例，配只重放那对建表／删表动作的并行件，打出同一签名与同一条失败语句；停并行件连跑三次分别 2.72／2.75／2.65 秒均过。单会话自扰已排除（`tests/` 内 0 处删表与降级）。支撑读数＝`/tmp/pytest-of-wanglin` 会话编号在测试窗口由 270 跳至 307。根除口径＝缺省测试库改为按会话隔离的绝对路径、外部显式 `DATABASE_URL` 照用，属测试面改动，本轮未实施。本轮写入面只有本节一行与台账 §21.38：产品代码 0 行、测试代码 0 行、现役容器与版本库 0 动作、共享 `./test.db` 0 写（复测 mtime 仍 `2026-12-20 01:27:09`／466944 字节）。详见台账 §21.38。 |
| v45 测试库按会话隔离轮 | 2026-12-20 01:4x | 业主令「按这个口径改 `tests/conftest.py` 的缺省测试库为按会话隔离，改完单跑那枚用例并复跑一次全套确认」。改法＝`DATABASE_URL` 未提供时用 `tempfile.mkdtemp(prefix="hermes-test-")` 的专属目录建绝对路径库文件（四斜杠，三斜杠会被读成相对路径），`os.environ.setdefault` 改 `if not os.environ.get(...)`，并注册 `atexit` 清理该目录；外部显式值继续照用，空值也不漏到 `.env` 的开发库。两面对照＝并行件（反复删表→等 1.2 秒→建表）钉在同一库文件上时，显式共用该库的用例被打红（`no such table: tenants`，与 §21.38 的 `tasks` 同一竞态形状），不设 `DATABASE_URL` 的新缺省侧连跑两次分别 2.60／2.62 秒均过＝尺子有效、通过非恒真。全套＝**279 过／8 跳／0 红／退出码 0／30.87 s**（01:42:44～01:43:17）；`py_compile` 退出码 0。共享库退出写入面＝跑完仓根 `test.db` 的 mtime 与字节数与开跑前同值（`2026-12-20 01:27:09`／466944），`/tmp/hermes-test-*` 残留 0。有意未动＝`ci.yml:35` 的 sqlite 档仍显式写 `./test.db`（外部显式值照用是本口径设计，托管运行器单会话无同树并发）、仓根遗留 `test.db` 不删（他侧可能按旧 conftest 跑）。既存 lint 一条＝`ruff check tests/conftest.py` 报 `I001`（第 26～27 行导入块排序），HEAD 同序属改动前既有，本轮未修。产品代码 0 行、迁移与编排件 0 份、现役容器与版本库与生产库与真实厂商各 0 次。详见台账 §21.39。 |
| v46 组一 K1～K9 落地轮 | 2026-12-20 14:0x～15:0x | 业主令「组一 9 项零裁定、零依赖，且全是『绝不双扣、绝不泄露』那一类——现在就能开工，执行」。九项全部落工作树：K1 计费未知即停（`app/providers.py:38/68/239/1166/1271`＋`app/worker.py:152-175`）、K2 并发判定移进同一把租户锁并补流式分支缺失的那道检查（`app/routes/tasks.py:113/140-151`）、K3 厂商响应体脱敏接上任务行与 SSE 两条出口（新建 `app/redact.py`＋`app/execution.py:421`＋`app/worker.py:174/191`）、K4 厂商端点复用 Webhook 的内网拒绝（`app/webhooks.py:119`＋`app/providers.py:1298`＋新键 `MODEL_PROVIDER_ALLOW_PRIVATE_NETWORKS`）、K5 凭证加密键版本化＋旧钥回解＋轮换工具（`app/credentials.py:19/61/68`＋`app/models.py:57/95`＋迁移 `20261220_019`＋`scripts/rotate_credential_key.py`）、K6 鉴权失败计数移出进程（`app/throttle.py:88/137/248-256`＋新键 `AUTH_FAIL_STORE_URL`）、K7 `/v1/models` 补鉴权（`app/routes/models.py:58`）、K8 管理员键去默认值（`app/config.py:15`，启动期硬断言因会先打红 `tests/conftest.py:20` 与 `ci.yml:57` 而暂缓）、K9 拒绝出口补机器可读表头（`app/routes/tasks.py:56`＋`app/throttle.py:248-256`）。部署件同步＝compose 两段补转发位、两份环境模板补键与释义、对账尺由 8 枚增至 12 枚。取证＝四份 `/tmp` 一次性探针合计 115 项／0 红，含差分（同一条检测喂原始正文命中全部诱饵；脱敏对普通散文与短十六进制逐字放行；K1 拨号在两态间读出 1 次与 3 次）。本轮自认失误 4 处已登记（K6 持锁重入、K6 管道解包把修剪值当计数值、K8 硬断言未做、一次 Edit 漏回一行导入）。新增测试同步债＝K4 的 12 处私网 `base_url` 夹具与 K7 的 2 处无钥 `/v1/models`，均为静态推断未实测。新登记缺陷＝N-7 厂商腿缺拨号期钉 IP（域名改指元数据地址仍可拨通）、N-8 限流按地址分桶会连累同址合法租户、`AgentCreate` 无厂商字段且上送被静默忽略。未执行＝pytest 0 次、门禁对账全套 0 次、迁移 019 对生产库 0 次、现役重建 0 次、轮换工具 0 次、真实厂商 0 次、版本库写入 0 次、前端 0 改动。详见台账 §21.46。 |
| v47 组一测试同步轮 | 2026-12-20 15:0x | 业主原样回贴 §21.46 的下一步那句并加「执行」＝点名「改夹具 → 跑 pytest → 跑门禁 → 报读数 → 回写台账」。改前基线实测＝**72 红／218 过／9 跳**（§21.46 第 7 档静态推断的 14 处低估了覆盖面，根因＝各文件共享 `_vendor()` 夹具，一处命中打红整档）。同步动作＝`tests/test_api.py` 13 处 `127.0.0.1:9` 改保留域 `vendor.invalid:9`、三份市场档各 1 处同改（这些文件的厂商调用全走替身，端点只是元数据）、`tests/test_phase_b_e2e.py` 在本机回环桩的夹具里打开 `MODEL_PROVIDER_ALLOW_PRIVATE_NETWORKS`（该档要真连，属开关既定用途）、`tests/test_catalog_derive.py` 两处 `/v1/models` 补租户 Key 头、`tests/test_marketplace_quotas.py` 三处替身异常补 `spend=SPEND_NONE`（K1 后「主厂商没拨通」＝可证明未计费才允许降级）。顺带修掉本轮新发现的两处产品缺口＝Messages 适配器的四条失败出口此前不走共用助手（既把厂商正文原文塞进错误消息＝K3 漏口，又把 529／连接被拒恒判「未知」＝K1 失效，删 `_anthropic_refusal` 改走 `_provider_refusal`／`_transport_failure`）、脱敏规则此前漏掉带连字符的厂商密钥形状（`sk-ant-`／`sk-proj-` 第二段仅三四字符，旧规则走空，`app/redact.py:26-31` 补多段式模式）。差分取证＝同一条 529 降级用例改前红改后绿（同一棵树）、旧规则单独检索 `sk-ant-…`＝0 命中而新规则命中、五段普通散文（含「key-value pair」「sk hypothesis」）逐字放行。读数＝全量 pytest **290 过／9 跳／0 红／31.61 秒**（节点数不变，本轮 0 新建用例）、门禁对账 **12 枚开关跨 7 处住宅 PASS／退出码 0**、一次性探针 24 项／0 红、改动面 8 份件 38 增／45 删；`ruff` 同规则集基线 19 条→改后 11 条、**按差集 0 新增**（一次作废入账＝HEAD 副本放 `/tmp` 跑 ruff 得「All checks passed」实为 snap 版读不到 `/tmp` 的 `E902`，换 `$HOME/kchk` 重跑）。新登记测试面缺口（只登记未实施）＝**K1 的花费契约在 `tests/` 内 0 引用**、K4 的私网 422 方向与 K7 的无钥 401 方向各 0 用例——本轮只把夹具挪出拒绝范围，未新增反向断言，补用例属测试代码新建需另次点名。未执行＝迁移 019 对生产库 0 次、现役重建 0 次（现役仍是改前镜像代，本轮与 §21.46 的产品改动对现役均未生效）、轮换工具 0 次、真实厂商 0 次、PostgreSQL 档本机 0 跑、版本库写入与推送各 0 次、前端 0 改动。详见台账 §21.47。 |
| v48 三类反向用例补仓轮 | 2026-12-20 16:1x | 业主原样回贴 §21.47 的待裁那句并加「执行」＝点名补 §21.47 第 8 档登记的三类用例（测试代码新建，产品代码 0 行）。三枚新节点＝`test_unknown_spend_attempt_withholds_the_next_vendor`（主厂商 408 属「可能已服务」档：备厂商回环桩必须 0 请求、链结果 `[unknown, pending]`、审计 `model_provider_failover_stopped` 点名被扣住的厂商；与既存 529 应降级那枚构成同一夹具的两档读数）、`test_registering_a_vendor_inside_the_network_is_refused`（私网 `base_url` 得 422 且明细点名规则与开关名、两种读法都不在册＝未落库、同负载打开开关得 201＝拒绝归因于规则而非 URL）、`test_models_endpoint_refuses_a_caller_without_a_tenant_key`（无头 401／未知 Key 401／管理员 Key 403 三条分支分开点名＋带 Key 200 正面控制）。反证＝三次「把规则拿掉」的变异（`_spend_for_status` 恒返 `SPEND_NONE`、开关置 `True`、`dependency_overrides` 摘掉 `get_tenant`）三枚节点全部转红；两次作废入账（K1 节点名少写后缀致 pytest「no match」、`-x` 加整文件选择跑成整文件）已改回逐节点重跑。读数＝全量 pytest **293 过／9 跳／0 红／33.44 秒**（节点 302＝299＋3）、门禁对账 **12 枚开关跨 7 处住宅 PASS／退出码 0**、改动面 3 份测试件 **87 增／0 删**、`ruff` 同三份件基线 9 条→改后 9 条**按差集 0 新增**（当场自修 `SIM117` 与 `I001` 各一处）。缺口现值＝`SPEND_UNKNOWN` 在 `tests/` 由 0 → 1 处引用；仍未覆盖＝流式链 unknown 分支、`worker` 未知花费不重试、域名解析到内网的 K4 变体、429 的 `X-Hermes-Reason` 表头（全仓 0 引用）。一次性变异插件已物理清除（复测残留 0）。未执行＝现役重建 0 次、迁移 019 对生产库 0 次、轮换工具 0 次、真实厂商 0 次、版本库写入与推送各 0 次、PostgreSQL 档本机 0 跑、前端 0 改动。详见台账 §21.48。 |
| v49 四枚缺口用例补完轮 | 2026-12-21 01:5x | 业主回贴 §21.48 的下一步那句、经选项确认「按序全做」并加「执行」＝按序点名三档：补 §21.48 第 6 档剩余的四项测试缺口，随后提交一次，随后一次合并重建。本节只记第①档（产品代码 0 行）。四枚新节点＝流式链在未知花费档同样停链（未吐正文时备桩 0 请求、链结果 `unknown`＋`pending`、审计点名被扣厂商；已吐半段时改说「output was already streamed」且不拨第三家，同一枚用例里两条停止事由各归各位）、异步任务两腿对照（未知花费＝拨 1 次、`self.retry` 未被调用、行落 `failed`、审计 `task_retry_suppressed_unknown_spend`；可证明未计费＝同样拨 1 次但重试被调用 1 次、行仍 `running`）、注册期五种内部拼写逐条 422 且不落库加两条公网形状 201、租户面 429 的机器可读表头（`X-Hermes-Reason`／`X-RateLimit-Limit=2`／`Remaining=0`／`Reset` 与 `Retry-After` 同值／审计 `auth_throttled` 恰 1 条且 `surface=tenant`；被封锁地址上管理员 Key 仍 429＝闸在比对之前）。两处口径更正＝「域名解析到内网」在注册期不可断（`url_is_publicly_routable` 按设计不跑解析器，该形状归 N-7 拨号期）、直接调用 Celery 任务时 `Task.retry` 因 `called_directly` 只重抛原异常（插桩读数＝任务体进入 1 次、拨号 1 次、行 `running`），故断言落在分支调用而非消息投递语义。取证＝变异反证 6 次全部转红，改动全在 `/tmp/redctl4/` 的副本内、主树 0 写、跑完逐枚 `sha256` 复原同值；全量 pytest **297 过／9 跳／0 红／退出码 0／33.28 秒**（节点 306）、门禁对账 **12 枚开关跨 7 处住宅 PASS／退出码 0**、`ruff` 以 HEAD 副本经标准输入对撞 11 份改动件**按差集 0 新增**（当场自修 `SIM117`、`I001` 各一处）、本轮改动面＝4 份测试件 **234 增／0 删**。未执行＝现役重建、迁移 `20261220_019` 对生产库、轮换工具、真实厂商、PostgreSQL 腿、前端、推送各 0 次；提交与重建读数以 §21.50／§21.51 为准。详见台账 §21.49。 |
| v50 提交与合并重建轮 | 2026-12-21 01:5x | 业主同一次点名的第②③档。第②档＝`git add` 逐枚点名 13 份路径（`app/providers.py`、`app/redact.py`、9 份 `tests/` 件、两份长文档）后一次提交，推送 0 次，提交后 `git status --porcelain` 0 行；提交前对全部新增行做凭据形状检索＝命中 3 处且逐条读原文均为脱敏规则自身的正则与释义，无真实物料入库。第③档＝按本栈固定写法（项目名 `hermes-oc`＋`--env-file ~/.hermes-oc/deploy.env`＋同带 `docker-compose.yml` 与 `deploy/docker-compose.agent2.example.yml`＋清华 `--build-arg PIP_INDEX_URL`）build api／worker／migrate 22 秒、`up -d` 约 5 秒，`hermes-oc-migrate-1` 退出码 0，postgres／redis／两运行时未被重建。改前现役＝容器内 `providers.py` `b5df2c82074c049c` ≠ 宿主 `9dad567e651ad7b0`、`app/` 仅 22 份且无 `redact.py`、库内版本 `20261219_017`；改后＝宿主 33 份 `.py` 与两容器逐枚 sha256 同值（排序后 `comm -3` 双向 0，首轮 `diff` 的 3 行差异经复核是容器内 `find` 排序差异）、两容器计数 23（含 新增件）、库内版本 `20261220_019` 且新列 `agents.model_api_key_version` 在册、`/health` 200、两运行时 `/config` 200（provider `hermes` 下 `[gpt-4.1, gpt-4o-mini]`、api 主机 `api.openai.com`）、四件的死注入 `OPENCODE_CONFIG_CONTENT` 均 absent、两容器内 `ENFORCE_MODEL_CATALOG=true`／`MODEL_PROVIDER_ALLOW_PRIVATE_NETWORKS=false`／鉴权 `10·30·60`／`AUTH_FAIL_STORE_URL` 空。自认失误＝为核构建参数而 dump 的 compose 输出把现役 `ADMIN_API_KEY` 与生产库口令明文带进会话输出（临时件同轮物理删除、复测残留 0，未入仓）；这两枚是现役值，不在 §14.9「口令不轮换」那条裁定的射程内，**是否轮换待业主点名**。未执行＝真实厂商业务调用 0 次、轮换工具 0 次、前端镜像未重建、推送 0 次、PostgreSQL 腿 0 跑。详见台账 §21.50 与 §21.51。 |
| v51 两枚现役凭据轮换轮 | 2026-12-21 02:0x～02:1x | 业主原样回贴 §21.51 的下一步那句并加「执行」＝点名「轮换 → 把 §21.50／§21.51 与 v50 的写回提交一次」，取推荐分支＝轮换。改前先量收件方＝现役 21 容器里只有 api（两枚）、worker（库串）、postgres（仅初始化读）三处持值，别的项目容器与仓内文件按字面 0 命中，根 `.env` 另有开发侧同长不同值未动。落点＝`~/.hermes-oc/deploy.env` 三行（写前 0444 副本、同目录临时件＋`os.replace`、模式复 0600、键数 48 不变、变化键恰三枚），新值只在盘上、读数以 sha12 表示；库侧经容器内 socket 执行 `ALTER USER hermes WITH PASSWORD` 得 `ALTER ROLE`（scram-sha-256，口令走标准输入不进 argv）。一次尺子作废＝首版对照走 127.0.0.1，而 pg_hba 对环回收 `trust`，旧口令也成功＝不证任何事，改走应用自身的 `postgres:5432` 后新口令通、旧口令 `password authentication failed`，据此另登记一项既有配置观测。一次非预期重建＝`up -d api worker` 因两枚值同处一份 env 文件把 postgres 一并重建（约 3 秒），数据未动＝干净关闭日志、alembic 仍 `20261220_019`、tenants 16／agents 18／tasks 30／model_providers 6 与改前一致，两应用件日志 0 条 traceback。验收＝`/health` 200、管理面旧 Key 401 新 Key 200 读到 16 租户、两运行时 `/config` 200（`hermes` 下 `[gpt-4.1, gpt-4o-mini]`）、容器 env 新值在册旧值 absent、四项运行时读数与 §21.51 同值。第二档＝仅带两份长文档一次提交、推送 0 次，新增 19 行凭据形状检索 0 命中且两枚旧值不在其中；§21.52 与 v51 落在提交之后未再获点名＝留工作树。待点名＝旧值仍留在 8 份历史副本加本轮写前副本共 9 处（含 `~/.hermes-oc` 的两份渲染件与一份证据件），物理清除属他轮备份不在 W-4 本轮口径内。未执行＝推送、轮换工具、加密键与运行时口令的轮换、租户 Key 变更、真实厂商业务调用、PostgreSQL 腿各 0 次。详见台账 §21.52。 |
| v52 旧值副本清除轮 | 2026-12-21 02:1x～02:2x | 业主令「按推荐清掉那 8 处旧值副本、本轮写前副本先留着，环回 trust 只登记不改，执行」。按值检索取落点（不按文件名枚举），逐枚留证路径／字节／权限／sha16／携带项后 8 枚全删（`~/.hermes-oc` 的 `deploy.env.bak-20261219-1424`、`pre-reboot-containers.json`、`render-no-override.json` 与 `~/backups/` 下 5 份副本），存在性复测残留 0；`~/.hermes-oc` 现余 4 项，证据目录只剩截图与结果件；按裁保留的 0444 写前副本在册未动。一处台账更正＝§21.52 第 8 档的「8 处」按三根目录写就，回扫把面扩到 `/tmp` 与 `~/.qoder` 后实为删前 23 处＝已删 8 ＋ 现余 15（写前副本 1、`/tmp` 往轮探针与暂存件 13、含旧库口令的会话转录 1）；那 14 枚不在点名射程＝未删待另次点名，会话转录属平台自身记录 AI 不动。正面控制＝按新两枚字面同面复扫唯一命中 `~/.hermes-oc/deploy.env`＝新值无第二落点。一处副作用如实登记＝`recover_deploy_env.py` 的唯一输入件随点名删除，该脚本成惰性件（现役 env 本身是权威源并有写前副本，不构成回滚缺口）。环回收 `trust`＝按裁 0 改动，pg_hba 第 119／121／124～126 行现值原样；并确立长期取证口径＝口令类改动的对照必须走应用实际连接路径，loopback 档因 `trust` 恒真。未执行＝版本库写入与推送各 0 次（本节写回落在上次点名提交之后＝留工作树）、现役 0 重建、`/tmp` 13 枚与会话转录未处置、真实厂商业务调用与轮换工具与 PostgreSQL 腿各 0 次。详见台账 §21.53。 |
| v53 `/tmp` 旧值副本清除轮 | 2026-12-21 02:2x～02:4x | 业主原样回贴 §21.53 的下一步那句并加「执行」＝点名「清除 `/tmp` 13 枚 → 逐枚留证后复测残留归零 → 回写 §21.54 与 v53」。动手前先把面扩到九根（`~/secrets_hermes`／`~/secrets{,_browser,_chat,_shop}`／`~/backups`／`~/.hermes-oc`／仓／`/tmp`，实读 58077 份／1508.6 MB，20 份超 12 MB 未读），据此旧值落点全集＝删前 17 处＝`/tmp` 13 ＋ 权威归档 2 ＋ 写前副本 1 ＋ 会话转录 1；新值复扫仍唯一命中 `~/.hermes-oc/deploy.env`。13 枚逐枚留证（字节／权限／sha16／携带项，明文不落输出）后 `unlink`，目录保留；归零读数用比点名更宽的尺＝13 条路径存在性 0 ＋ **整个 `/tmp` 按旧值字面复扫 0 份** ＋ 现役 7 容器 0 重建 ＋ 写前副本 0444 在册。一处尺子作废（自认）＝首测把 `~/secrets_hermes/ledger/CHECKSUMS.sha256` 报成「38 条全缺失」，根因是按清单所在目录而非归档根解析路径，按归档根复测＝38 条／0 缺失＝权威归档完好；留下的清单缺口如实登记＝`/tmp/st3/off/.../MANIFEST.sha256` 与两枚 offsite 清单各现 1 条缺失（暂存树不自洽，权威件不受影响）。新事实（不在射程未动）＝**权威归档仍是旧值**：`~/secrets_hermes` 的两份 `deploy.env` 副本含被换掉的两枚值，`db-dumps` 内 `roles.*.sql` 的 SCRAM 验证串属旧口令，收纳台账 D4b 那条验证自此失效；归档自带漂移检测（曾在第 133 行报「待刷新 1＝`env/deploy`」）与收纳入口 `tools/collect.sh`，属业主凭据家＝未点名不写，推荐下一轮点名做归档同步。另两处历史行自此指向不存在的路径（收纳台账第 95／99 行，按只增不改不回改）。未执行＝版本库写入与推送各 0 次（本节写回在上次点名提交之后＝留工作树）、归档未刷新、会话转录未处置、现役 0 重建、真实厂商调用与轮换工具与 PostgreSQL 腿与恢复演练各 0 次。详见台账 §21.54。 |
| v54 归档刷新与尺子自检轮 | 2026-12-21 04:2x～04:3x | 业主令「建议下一轮执行：collect.sh → selftest.sh → 收纳台账追加轮换记录」，范围＝业主凭据家 `~/secrets_hermes` 的收纳系统，平台代码与测试 0 改动。先读后跑：默认 `collect` 第四段会写外接盘并按保留数清理，实测盘上恰 10 份＝脚本默认值，故以 `HS_OFFSITE_KEEP=11` 跑同一支脚本＝本轮清理 0 份、最旧镜像 `20261219T060644Z` 在位。改前 `check` 待刷新 1＝`env/deploy`（归档 `143eb9cad4a3f5e9` vs 正源 `be2f45e15bc0a282`，键名集合无差＝只有值变）；收纳一轮 20:22:04Z 复制 3／跳过 14／源缺 0／判红 0，旧份由脚本自动留底 `env-backups/20261220T202204Z/`，库转储因口令变重转四件（含带新 SCRAM 串的 `roles.sql` 与在册清单：AMD 164 B／OpenRouter 184 B 两枚存钥、余四枚未存、Agent 自带钥行 0），外盘新镜像 43 件逐件一致；改后 `verify` 一致 43／漂移 0／丢失 0／未登记 0（基线 38 → 43）、`check` 待刷新 0，现役 0 重建、`/health` 200、alembic `20261220_019`、租户 16／Agent 18／任务 30／厂商 6 未变。**新登记缺陷（自检件自己的尺）**：`selftest` 四条里 S3「同值该跳」读 0、rc 1，其余三条（S1 漂移 1／S2 未登记 1／S3 改指纹转储 1／S4 两向）均在册。定性＝归档尺本身有效：现库在册凭据指纹与最新戳那份同值，真跑必走跳过分支，收纳台账 §6 有过该读数；根因在自检复制循环不带 `-p`（`selftest.sh:23-26`）使临时区 mtime＝复制时刻，而转储闸门与 S3 都以 `ls -1t` 首份认最新（`collect.sh:222`、`selftest.sh:48`），本轮 `find` 遍历序把 `20261219T062352Z` 排在最后，假内容复现命中同一形状（按名排序末份才是新戳）。建议那两处改按名末份、复制加 `-p`，未点名不改业主收纳件。收纳台账按只增口径追加 §10（270 → 309 行／`d65c379e1c1d0aac`／600，写前 0444 副本已落 `~/backups/`），追加后 `index`＋`verify` 复算仍 43／0／0／0。**载体全集更正（首次把外接盘列入根）**＝旧值按值命中 21 枚＝归档 2＋外盘 16（分布 11 个镜像目录）＋写前副本 1＋会话转录 2，`/tmp` 与 `~/.hermes-oc` 各 0；据此把 v53 那句「转录 1」更正为 2——第二枚是本会话自身的转录件，按值定位到 17:51:21Z 一条 tool_result（compose 渲染件含旧库口令与旧管理面 Key）及两条复述它的思考块。新值按值命中 3 枚＝正源＋归档 `env/`＋新镜像 `env/`，无第四落点。两枚均已停用＝历史泄露而非有效凭据；归档与外盘那份是改前回滚点，按裁只登记不处置。未执行＝版本库写入（§21.53～55 与 v52～54 留工作树）／推送／`recovery-drill.sh`／补跑 mirror（盘上镜像早于 §10，下一次每日定时轮 12-21 09:48 CST 带上盘并按保留数 10 清旧两份）／`tools/*.sh` 改动／pytest 与门禁／真实厂商业务调用／PostgreSQL 腿各 0 次。详见台账 §21.55。 |
| v55 收纳件取戳口径修正轮 | 2026-12-21 04:3x | 业主原样回贴 v54 那句待裁并加「执行」＝点名改两处取戳口径、复跑 `selftest` 取四条读数、回写 §21.56 与 v55。射程＝业主凭据家的两份收纳脚本，平台代码／测试／现役／生产库 0 改动；写前 0444 副本已落 `~/backups/`（`collect.sh` 25169 B、`selftest.sh` 4446 B）。改三处＝`tools/collect.sh:222` 与 `tools/selftest.sh:48` 的取最新戳由「`ls -1t` 首份」改「按名排序取末份」（戳名字典序＝时间序，与 mtime 解耦），`tools/selftest.sh:25` 临时区复制加 `-p`；`bash -n` 两件 rc 0、`cells` 冒烟 rc 0，`os.replace` 后显式复权限 0700／0600 并 `stat` 复测（现值 `c0ecbd4f7f5fddad` 25305 B／`6d577224deee4f7e` 4563 B）。**改判差分两格**＝S3「同值该跳」由 0 → 1，`selftest` 由判红 1 项／rc 1 → **判红 0 项／rc 0**（复基线前后两跑一致）；对称证据＝改完即刻 `verify` 报漂移 2（正是这两份脚本，一致 41／丢失 0／未登记 0）＝基线尺当场抓到自改、不是恒绿，`index` 复算后回 43／0／0／0、`check` 待刷新 0。一处读数噪声登记＝`index` 前那跑 S1 报漂移 3＝两份脚本自改各 1 枚加自检 mutation 1 枚，复基线后回 1；定式＝改归档件后要先 `index` 再跑反证。同类两处**未点名只登记不改**＝`collect.sh:351`（`ls -1dt` 首份认最新镜像）与 `:387`（同一把尺决定清理名单，落在删除路径，fuseblk 目录 mtime 可靠性未测），建议同改按名排序待另次点名。收纳台账追加 §10.6（309 → 317 行／`4ed83d5405739958`／600）后 `index`＋`verify` 仍 43／0／0／0；盘上镜像仍早于 §10～§10.6，下一次定时轮 12-21 09:48 CST 带上盘并按默认保留数 10 清最旧两份（脚本自身语义，本轮清理 0 份）。未执行＝版本库写入（§21.53～56 与 v52～55 留工作树）／推送／`recovery-drill.sh`／按值清历史份／现役重建／真实厂商业务调用／pytest 与门禁各 0 次。详见台账 §21.56。 |
| v56 提交、外盘取序修正与恢复演练轮 | 2026-12-21 05:2x～05:3x | 业主原样回贴 v55 那句下一步并加「执行」＝按序三档：提交四段写回 → 改收纳件 `:351`／`:387` 同形两处 → 复跑 `recovery-drill.sh` 验新 SCRAM 串。**第一档**＝`git add` 只点两份长文档、一次提交、推送 0 次；提交前按值（轮换前后各两枚）与八类凭据形状（`sk-` 多段／`ghp_`／`github_pat_`／`AIza`／PEM 私钥头／带凭据 URL／`Bearer` 长串／32 位以上连续十六进制）检索新增行＝全 0 命中。射程更正＝盘上待提交实为**五段**（台账 §21.52～56 与方案件 v51～55，69 行纯尾插，差异头两处 0 删除），点名说四段是因为上一次提交在前、§21.52 与 v51 写回在后，而版本库写入按文件粒度切不开＝如实随批带上，提交后两份件工作树干净。**第二档**＝两处外盘取序由「`ls -1dt` 首份」改「`ls -1d` 按戳名排序末份」（清理名单取倒序，要新→旧），写前 0444 副本 `collect.sh.20261221-052912.before-offsite-tsfix`，改后 25577 B／`bb458a13bf628e17`／0700 复测在册，`bash -n` 与 `cells` rc 0，`diff` 变更行集合恰为这两行。自误一处当场抓到＝首版补丁漏了 `-d`，多枚目录匹配时 `ls` 下钻列正文，把 `收纳台账.md`／`tools` 数成镜像份数、清理名单混进 11 行目录内条目；定式＝`-d` 的去留要由探针判定，不按上一处形状照抄（`:222` 是文件级 glob，本不需 `-d`）。新尺反证＝临时区造 mtime 序与戳名序分歧的现场，旧尺把最旧份认成最新并把**最新镜像列入清理名单**、新尺两处均正确；真盘现读两把尺同值（末份 `20261220T202204Z`、第 11 份 `20261219T060644Z`）＝本轮无已发生的切错份，改动属防御性，外接盘现存 11 份对默认保留 10。按定式先 `index`（REGISTRY 36 行／CHECKSUMS 43 份）再 `selftest`＝六读数全 1、判红 0、rc 0，`verify` 43／0／0／0、`check` 待刷新 0。**第三档**＝演练件原样跑 14 PASS／1 FAIL（D4b）／rc 1，根因按盘取证＝该件 `:77`／`:89` 的「`ls` 首份」实取最旧 `20261219T051923Z`（roles 件 `fa24c868fe14918e`＝轮换前 SCRAM 串）去对已刷新的归档新口令＝跨代对撞必红；D4h 回环强制口令 2/2 行＋D4a 错口令必拒都在册＝尺非假绿。为答那一问另在 `/tmp` 一次性副本上只改那两处取戳（业主件 0 改动，跑后正主 sha16 仍 `8633ebe23531ec97`）＝**15 PASS／0 FAIL／rc 0**，D4b 转绿＝轮换后的归档库口令 ↔ 归档 roles 串 ↔ 真连真解**已验证可用**；副本同轮删除、残留 0。同形两处（演练件 `:77`／`:89`）未点名只登记，建议同改或把取戳口径并入共用函数。副作用读数＝现役七容器 `Up 3 小时` 未重启、`/health` 200、drill 容器与具名卷残留 0、收纳三件权限 0700／0700／0600。未执行＝推送／补跑 `mirror`（外接盘镜像仍早于收纳台账 §10～§10.6，12-21 09:48 CST 定时轮上盘并按保留数 10 清最旧那份，属脚本自身语义）／按值清历史份／真实厂商业务调用／pytest 与门禁各 0 次；§21.57 与 v56 落在本次提交之后＝留工作树待另次点名。详见台账 §21.57。|
| v57 演练件取戳、外盘镜像与真实厂商首轮调用轮 | 2026-12-21 06:0x～06:1x | 业主原样回贴 §21.57 的下一步那句并加「执行」＝按序四档：改演练件 `:77`／`:89` 两处取戳 → 补跑 `mirror` → 提交 §21.57 与 v56 → 真实厂商首轮业务调用重试验证。第一档有一次自误如实登记＝首版「修复」只在原行行尾追加说明、`head -1` 原样留在盘上，22:04 那次按原样跑仍然 D4b 红（14 过／1 红／退出码 1），靠把两行正文整段打印（不采信差异头行号与按字符截断的显示）才抓到；改后两处均为「按名排序取末份」，现值 14465 字节／`f26087538c88fe19`／0700，`bash -n` 退出码 0、差异行集合恰这两行，写前 0444 副本已落 `~/backups/`。改后跑业主正主件＝**15 过／0 红／退出码 0**，D4b 转绿＝轮换后的归档库口令 ↔ 归档 roles 串 ↔ 一次性库真连真解闭合；D1／D2／D4a／D4h／D5a／D5b／D5c／D6／D7／D8 同轮在册，D9 演练残留 0。第二档＝`HS_OFFSITE_KEEP=12` 跑 `mirror`（默认保留 10 会清最旧 `20261219T060644Z`，属业主历史件）＝盘上 11 → 12 份、新镜像 `20261220T220646Z` 43 件逐件一致、清理 0 份；按定式先 `index`（REGISTRY 36 行／CHECKSUMS 43 份）再 `selftest`＝六读数全 1／退出码 0，`verify` 43／0／0／0、`check` 待刷新 0。第三档＝只点两份长文档路径、一次提交、推送 0 次，提交前新增行按值与八类凭据形状各 0 命中，提交后工作树现读干净。第四档＝认证口径先更正（§21.22 的管理 Key 加 `X-Tenant-Id` 在双入口拆分后返 403，见 `app/auth.py:40-48`），改用留存租户探测 Key；一次异步最小流量调用 → 202 排队 → 首次轮询即成功，任务号 `382058cc…`，答复 `ping`、厂商 openrouter、用量 29/140/169、耗时 2823 毫秒、`provider_attempts` 单条成功（未走降级），worker 日志有真拨号记录 `POST https://openrouter.ai/api/v1/chat/completions 200`，同窗两容器错误级日志 0 条。落库面＝用量表加 1 行、任务表 30 → 31 且无未终态残留、**厂商表与记忆表的增删改计数器与调用前基线逐格同值**（N-6 在本链路不复发）；快照两枚 Key 字段均为空值、按两种凭据形状各 0 命中；本轮未计费（成本与商品字段空）。现役 0 重启、`/health` 200、仓库工作树干净。真实厂商接线档位现读＝异步全链路两次拨通（AMD 12-19、OpenRouter 本轮）；尚未验证＝运行时层首轮、Messages 协议、按能力拒绝、降级切换、自带 Key 与计费落账、PostgreSQL 侧仓内用例；pytest 与门禁本轮 0 改代码故未跑。详见台账 §21.58。 |
| v58 收纳件取戳共用函数轮 | 2026-12-21 06:1x～06:2x | 业主原样回贴 §21.58 的下一步那句并加「执行」＝按序点名三档：提交 §21.58 与 v57 → 修方案件 v22 那行的未转义竖线 → 把取戳口径并入 `collect.sh` 共用函数。第一档＝只点两份长文档路径、一次提交、推送 0 次，提交前新增行按值与八类凭据形状各 0 命中，提交差异＝纯插入 19 行／0 删除。第二档＝第 546 行反引号内管道命令补转义，差异块恰 `@@ -546 +546 @@`（1 增 1 删），修复后版本表 58 行的未转义竖线计数全为 4＝表格按原列数恢复渲染；写前态即刚提交的版本库内容，可只读取回，故未另落仓外副本。第三档＝新增 `newest_stamp`（按戳名取末份）与 `stamps_desc`（新→旧清单）两个共用函数，四处接线（`collect.sh:241`／`:370`／`:406`、`selftest.sh:48`），实现走 `find` 限定深度与类型，规避含空格路径与无匹配报错；演练件两处按前轮裁定保持内联。改后现值＝`collect.sh` 26719 字节／`c7595438ed811bd3`／0700、`selftest.sh` 4572 字节／`d5f25d560e0070b9`／0600，`bash -n`（只解析语法不执行）两件退出码 0、`cells` 冒烟退出码 0；写前 0444 副本已落 `~/backups/`（`…061856.before-shared-fn` 两份）。三把反证＝① 修改时间序与戳名序反向时旧尺会把最新镜像列入清理名单、新尺两处正确（第一次赋值方式让两序同向、当场改成反向才出现分歧）；② 含空格目录名新尺命中、未加引号的通配写法返回空；③ 隔离根整轮跑镜像与清理（保留数 4）＝43 件逐件一致、按名序恰好清最旧两份，外接盘真值仍 12 份未动。搭建隔离区时自误一处＝重复拷入 `ledger` 造成嵌套多出 62 件，镜像尺当场报不一致，比对路径清单确认属搭建噪声后重建干净副本回 43 件一致；临时区当轮删除、残留 0。复基线四把尺＝`index` 36 行／43 份、`selftest` 六读数全 1／判红 0／退出码 0（其中两格经由新函数，构成接线的正样本）、`verify` 43／0／0／0、`check` 待刷新 0／源缺 0／共 15 格。本轮平台代码／仓内测试／现役容器／生产库／真实厂商请求各 0 改动 0 次；下一次定时轮 12-21 09:48:20 CST 将在现役脚本上首次执行改动后的清理名单尺（默认保留数 10，外接盘现 12 份，会清按名最旧三份）。尚未执行（NOT EXECUTED）＝pytest 与静态门禁、PostgreSQL 侧仓内用例、恢复演练复跑、本档 v58 与台账 §21.59 的提交、推送。详见台账 §21.59。 |
| v59 提交、外盘镜像与远端推送轮 | 2026-12-21 06:2x～06:3x | 业主原样回贴 §21.59 的下一步那句并加「执行」＝按序点名三档：提交 §21.59 与 v58 → 补跑外盘镜像（保留数临时设成现份数＋1）→ 推送。第一档＝提交前只读到这两份长文档改动（台账尾插 18 行、方案件 2 增 1 删）、只点这两条完整路径、一次提交、提交后工作树 0 行；新增行按 7 枚在册密钥类键值与八类凭据形状各 0 命中。第二档＝跑前外接盘现读 12 份，以保留数 13 跑同一支收纳脚本 → 新镜像 `20261220T222605Z`、43 件物料逐件内容哈希全一致、盘上 12 → 13 份、清理 0 份；跑后 `verify` 43／0／0／0、`check` 待刷新 0＝镜像只读归档不改归档。第三档＝推送前同轮重测未推提交数＝16（含并发执行者此前未推的批次，一并发布），推既有远端跟踪分支、非强推、未改版本库配置；推送后与远端同步、未推 0。发布面另补一道尺＝把 16 次提交的全部新增行（18137 行）整体过一次：7 枚在册密钥类键值全部 0 命中，两枚形状报中的 7 处逐条判读为替身或占位串（库连接串的替身用户名与口令段、`<密码>` 占位、`not-a-real-key` 一类），故**在册凭据 0 处进远端**。定式＝发布类动作要对整批差异重测，不只测本轮自写的二十行。改后清理尺本轮仍只跑「列名单、不清」这一半（保留数上调使名单为空）；下一次真实删除点＝定时器 12-21 09:48:20 CST，默认保留 10 而盘上现 13 份 ⇒ 新增第 14 份后按戳名序清最旧四份（`20261219T060644Z`／`061026Z`／`061151Z`／`061223Z`），要不要上调保留数待业主裁。本轮平台代码／现役容器／生产库／真实厂商请求各 0 改动 0 次；尚未执行（NOT EXECUTED）＝pytest 与静态门禁、PostgreSQL 侧仓内用例、恢复演练复跑、本档 v59 与台账 §21.60 的提交。详见台账 §21.60。 |
| v60 隔离根真跑清理与保留数上调轮 | 2026-12-21 06:2x～06:3x | 业主原样回贴 §21.60 的下一步那句并加「执行」＝按序点名三档：提交 §21.60 与 v59 → 隔离根以保留数 2 真跑一次清理 → 外接盘保留数处置。第一档＝只点两条长文档路径、一次提交、推送 0 次（本轮未点名），提交前差异＝台账尾插 12 行／方案件 1 行、7 枚在册密钥值与八类凭据形状各 0 命中，提交后工作树 0 行。第二档＝删除分支第一次实跑：隔离归档副本＋隔离镜像根＋保留数 2，预置 5 份戳名目录且**把修改时间设成与戳名序相反**；结果＝新镜像建立后恰好删掉按名最旧四份，留下新镜像与名序第二新那份（那份按修改时间是最旧，旧尺必删它）⇒ 取序确按戳名且真删；同轮复测真盘跑前跑后均 13 份、最新份未变、归档两份台账哈希逐枚同值、`verify` 43／0／0／0、`check` 待刷新 0、临时区当轮删除残留 0。开关差分＝保留数 13 清 0 份 vs 保留数 2 清 4 份＝该变量真驱动删除循环。隔离跑出的一行「缺份 13 份」＝随源拷贝的覆盖台账指向真盘，属搭建噪声；顺带登记既有语义＝「缺份」只告警不判红、退出码仍 0（要升硬闸另次点名）。第三档＝两支里取不删业主历史份那一支：服务体加 `Environment=HS_OFFSITE_KEEP=20`（实测每份镜像 236～263 KB、13 份合计 4.5 MB、盘上另有 1.2 TB 空闲；维持默认 10 会让下一次定时轮清掉按名最旧四份 `20261219T060644Z`／`061026Z`／`061151Z`／`061223Z`），脚本默认值 10 未动，写前 0444 副本已落 `~/backups/`，单元件 921 → 1459 字节／`16f655bd35fccb98`／664；重载退出码 0、生效值现读含 `HS_OFFSITE_KEEP=20`、单元件校验退出码 0。读数更正一条（本轮动作所致）＝重载让用户管理器重算随机延迟，下一次触发由 §21.60 预报的 12-21 09:48:20 CST 变为现读 **12-21 09:54:35 CST**；按新保留数 20 与盘上现 13 份，该轮清理名单为空＝不再清任何历史份。定式＝改了单元件的触发或环境要同轮重读生效值。仍未证到＝真盘是 fuseblk（非 Unix 权限的文件系统），删除路径只在 ext4 临时根验过，**外接盘上的目录删除本身仍未实跑**（要证需在真盘造可删探针目录＝业主侧写入，未点名不做）。本轮平台代码／现役容器／生产库／真实厂商请求各 0 改动 0 次；尚未执行（NOT EXECUTED）＝pytest 与静态门禁、PostgreSQL 侧仓内用例、恢复演练复跑、本档 v60 与台账 §21.61 的提交、推送。详见台账 §21.61。 |
| v61 推送、缺份硬闸与真盘可删探针轮 | 2026-12-21 06:4x～06:5x | 业主原样回贴 §21.61 的下一步那句并加「执行」＝按序点名四档：提交 §21.61 与 v60 → 推送 → 把「缺份」升成判红并配一次反证 → 在真盘跑一次可删探针闭合外接盘删除路径。第一档＝只点两条长文档路径、提交后工作树 0 行。第二档＝非强推，推送前同轮重测未推 **2 份提交**（不沿用上一轮 16 份的时点读数），推后现测未推 0／远端与本地同点；范围内的凭据扫描出一次口径更正＝按值长度筛报 11 处，逐条回读实为回环地址一类非凭据配置值（作废），改按密钥类键名收敛为 7 枚在册值、范围内各 0 命中，八类形状命中逐枚回读原行均为占位或诊断串。第三档＝`collect.sh` 的 `mirror_gap_check` 缺份分支由打印告警改判红（进末尾累计闸，退出码非 0），登记行状态列「告警」→「判红」，函数上方补两行注释钉住「保留数清理行与业主豁免行仍是白名单不受影响」；件 26719 → 27016 字节／`c7595438ed811bd3` → `0430ef059b47dc12`／700 位保持（`os.replace` 后重设执行位）、`bash -n` 退出码 0、写前 0444 副本已落 `~/backups/`。反证四格（隔离根，真盘真台账零写入）＝齐全不报、缺一份即「判红：外盘镜像缺份 1 份」＋退出码 1、补豁免行转绿、补清理行转绿；同场景改前／改后切换＝改前告警且退出码 0、改后判红且退出码 1，证硬闸由本次改动引入。两遍搭建读数作废并登记原因＝截断覆盖台账使后段清理与豁免行丢失（2／1／1）、整份台账指空镜像根使真盘 13 份全判缺（14／13／13），改法是先按台账为每个「已校验」目录建占位目录。改动后真归档区复测＝自检退出码 0（六枚读数各 1，兼证新硬闸不在临时场景假红）、基线 43 份、核对一致 43／漂移 0／丢失 0／未登记 0、对账待刷新 0／共 15 格。第四档＝在业主外接盘造探针目录 `19700101T000000Z`（按名最旧）后以保留数 14 跑真镜像：新镜像 `20261220T224359Z`（43 件逐件一致）＋清理行删掉探针＋链检按豁免计 6 份＋判红 0 项＋退出码 0；复测探针已物理不在、盘上 14 份且最旧仍是 `20261219T060644Z`＝业主 13 份历史镜像 0 份被删、覆盖台账 33 行末行为本轮清理登记。三件事同轮闭合＝新硬闸在真实数据上判红 0 项、fuseblk（非 Unix 权限的外部文件系统）目录删除可行、清理与豁免白名单不假红；§21.61 第 9 档那格未证项就此闭合。本轮平台代码／现役容器／生产库／真实厂商请求各 0 改动 0 次；尚未执行（NOT EXECUTED）＝pytest 与静态门禁（代码 0 改）、PostgreSQL 侧仓内用例、恢复演练复跑、本档 v61 与台账 §21.62 的提交与再次推送。详见台账 §21.62。 |
| v62 恢复演练复跑与看板刷新轮 | 2026-12-21 06:5x～07:0x | 业主原样回贴 §21.62 的下一步那句并加「执行」＝按序点名四档：提交 §21.62 与 v61 → 推送 → 复跑一次恢复演练（让演练件在同轮吃到新硬闸）→ 看板刷新。第一档＝只点两条长文档路径，范围内密钥类键名 2 枚（一枚取保留份数、一枚只有键名无值）、形状命中 1 处回读为省略号截断的占位串，提交后工作树 0 行。第二档＝非强推，推前重测未推 1 份、推后 0 份、远端与本地同点。第三档＝演练件退出码 0、结论 PASS 15／FAIL 0，含外盘镜像 43 件自证与正源同值 4/4、一次性库真还原（`model_providers` 6 行·存钥 2 行）、回环强制口令在册＋错口令先拒再验归档口令真通过、归档主钥解出 2 枚在册厂商钥（只报长度与明文摘要前 16）＋随机钥被拒、两把隧道私钥派生公钥同值 2/2、证书成对且 2027-03-02 到期、卷内配置解析通过、演练目录与容器与具名卷删净。**硬闸吃到那一格的证法与边界**＝演练脚本本身不走链检，故从演练所用同一份归档副本截出 `mirror_gap_check` 函数正文（976 字节，含两处新串），登记函数桩化为空后跑两格：真盘视角判红计数 0（链检绿、按豁免计 6 份）、遮一份视角判红计数 1（「判红：外盘镜像缺份 1 份」）；对外接盘零写入（跑前跑后 14 份、覆盖台账同哈希），退出码那一格沿用上一档整脚本切换差分不重证。自纠一条＝清场用按名匹配进程的命令吃到自身 shell 被信号 15 中断，改用 `ps` 现读具体号逐个停，预览服务与端口最终复测各 0、临时件残留 0。第四档＝跑仓内既有 `site-progress/tools/extract_docs.py` 重生成快照（页面三件零改动、页脚未追加过程记录）：旧件 249412 字节／`da22183750e35a6a`（写前态＝版本库内那份）→ 新件 252360 字节，条目 172 → 174，唯一分类变化＝缺陷 6 → 8，新增两枚逐条回读为 N-7／N-8（他侧 12-20 已登台账的行首次被抽取吃到），层标注 23／未标注 151、清单勾选 38、轮次标签 4、排除表 63 均不变；本机无头 Chrome 真机复测＝174 枚条目＋100 枚胶囊＋七张计数卡（174／90／58／0／21／8／0）＋控制台错误 0 行＋页面非空。本轮平台代码／现役容器／生产库／真实厂商请求各 0 改动 0 次；尚未执行（NOT EXECUTED）＝pytest 与静态门禁、真实厂商调用、本档 v62 与台账 §21.63 及看板快照的提交与推送。详见台账 §21.63。 |
| v63 推送、真盘端到端判红闸与取数源方案轮 | 2026-12-21 08:1x～08:2x | 业主原样回贴 §21.63 的下一步那句并加「执行」＝按序点名四档：提交 §21.63 与 v62 及看板快照 → 推送 → 真盘另跑一次完整镜像让定时链路端到端吃到判红闸 → `recover_deploy_env.py` 取数源重建方案出稿。第一档＝只点三条路径（两份长文档＋看板快照），提交后工作树 0 行。第二档＝非强推，推前重测未推 1 份、推后 0 份、远端与本地同点。第三档前置事实＝`check` 报「待刷新 0／源缺 0／共 15 格」⇒ 归档物料与正源逐格同值，同键尺（只量物料、排除两份每轮重写登记件）同值是确定结果，故真盘那一次只能走「跳过同值」分支——完整镜像在现值下不可达属幂等闸生效，不是尺坏。真盘那轮（外接盘保留数 20、必挂载开关置 1，与 09:45 定时器同一组环境量）读数＝跳过同值（最新镜像目录现存 49 件）→ 链检不判红（按豁免计 6 份）→ 本轮判红 0 项 → 退出码 0；盘上仍 14 份、最新份未变；覆盖台账 33 → 34 行、`412947559e7a44a1` → `a8b113db9c0d344f`。完整路径那一轮改在归档区外的临时镜像根跑（真归档区只读）＝走满建目录、逐件回读、清单与同键标记落盘，43 件物料逐件一致，随后链检判红「外盘镜像缺份 14 份」→ 本轮判红 1 项 → 退出码 1，证到硬闸沿未改写的整支脚本一路传到末尾累计闸；绿控＝同一脚本同一台账、盘根预置台账在册的 14 个目录名 → 链检不判红、判红 0 项、退出码 0，两档只差「份齐不齐」⇒ 红是条件性的。真盘全程 0 写入（盘上无本轮时间戳目录），被追加两行的真台账按整件还原并复测回 34 行／`a8b113db9c0d344f`；清场复测＝场景目录 0、归档区内自造前缀 0、`verify` 43／0／0／0。自纠一条＝第一次把临时镜像根建在归档区内部，镜像段源与目的同根自嵌套，报出「镜像回读不一致 48 件」假红且物料件数被自造件虚增成 93，改法＝场景根一律落归档区外，重跑方得 43 件。第四档＝本档新增 §14 取数源重建方案（脚本 0 行改动）；顺带量到脚本名册与逻辑三处漂移＝`EXPECTED` 50 键对现役 env 48 键（现役多一枚 `MARKETPLACE_GATE_ENABLED`）、`OPENCODE_SERVER_PASSWORD` 列在名册却被剔除后无赋值点、`DEFAULTS` 的 `ENFORCE_MODEL_CATALOG=false` 与仓内 compose 两处默认及现役 env 的 `true` 反向。一条现读发现只登记不处置＝`~/.ssh/` 两把隧道私钥与公钥本轮不在位（目录修改时间 08:17，08:16:37 的 `check` 尚报源缺 0），全盘按名 0 命中、无进程持打开文件描述、`~/.ssh/config` 引用 0 行，归档与外盘镜像那两枚身份未变＝可恢复。本轮平台代码／现役容器／生产库／真实厂商请求各 0 改动 0 次；尚未执行（NOT EXECUTED）＝pytest 与静态门禁（代码 0 改）、真盘完整镜像那一格（需物料实质变化或另次点名加显式强制开关）、脚本与收纳件的改写、本档 v63 与台账 §21.64 的提交与推送。详见台账 §21.64。 |
| v64 隧道私钥归位与外接盘强制镜像轮 | 2026-12-21 10:0x～10:2x | 业主原样回贴 §21.65 的下一步那句并加「执行」＝按序点名四档：提交 §21.64 与 v63 → 推送 → 按裁处置 `~/.ssh` 隧道私钥（归位或改判撤用）→ 镜像段加显式强制开关并在真跑一次完整镜像。第一、二档＝只点两条长文档路径，提交后工作树 0 行；非强推，推前重测未推 1 份、推后 0 份、远端与本地同点。第三档＝取「归位」那支（依据＝归档与外盘镜像件身份复测未变、离线派生能自证配对；消失是何人何时以何方式仍未查明，归位不当结案，「撤用并轮换」那支未走）：以 0600／0644 落回 `~/.ssh/` 四件，三源同身份对撞 4/4、私钥派生公钥与归档公钥同值 2/2、网络 0 次；`index` 复基线后名册五格在位由否转是，`verify` 43／0／0／0、`check` 待刷新 0／源缺 0／共 15 格，§21.64 那条「下一次对账会读成源缺」的预测不再成立。第四档＝收纳脚本镜像段的同键命中分支加 `HS_OFFSITE_FORCE=1`，只放开「跳过」这道闸，建目录／逐件回读／保留数清理／末尾链检一律照走；件 27016 → 27693 字节／`0430ef059b47dc12` → `f7d5e1a5136c8aa1`／700 位保持、`bash -n` 退出码 0、写前 0444 副本已落 `~/backups/`。开关差分三档：不设开关那一次跑出完整镜像而非跳过＝同键尺命中不成立，唯一变化比对项是被射进物料射程的脚本自身正文（同键值 `a0d2426e2654360e…` → `d02f2c2a6bc7269a…`），故该次不算「关」档；设 1 且同键成立时打新增「强制」行并仍出全量镜像 `20261221T021350Z`；不设且同键成立时报「跳过…现存 49 件」且盘上份数不变 ⇒ 两向各有读数。真盘完整镜像那一格＝外接盘 14 → 16 份（两份新目录各 49 件、按镜像内清单自证 OK 43／FAILED 0、最旧 `20261219T060644Z` 仍在＝业主历史份 0 删）、覆盖台账 34 → 38 行／`a8b113db9c0d344f` → `ddc65b43024b0447`、盘用量 6 MB／空闲 1237517 MB；代价登记＝强制那份与既有最新镜像等值属重复份，按值清历史份仍待另次点名。改后脚本四把尺自检 S1 漂移 2／S2 未登记 1／S3 1·1／S4 1·1＝退出码 0，临时区当轮删净（自造前缀 0、场景目录 0）。自纠＋定式复述＝改归档件后核对先报「一致 42／漂移 1」，唯一漂移件正是本次补丁的脚本本身，按定式先复基线再复测得 43／0／0／0；凡改归档射程内的脚本或名册，同键尺随之变化、下一轮镜像必出全量，不是跳过闸失效。本轮前段另量到用户级定时器 12-21 09:53:09 CST 首次到点自跑成功（退出状态 0、登记「复制 0／跳过 12／源缺 4／判红 0」，那 4 格＝当时未归位的隧道件），下一次预报 12-22 09:47:02 CST。§14 取数源方案本轮未动（仍是出稿态、脚本 0 行改动）。本轮平台代码／现役容器／生产库／真实厂商请求各 0 改动 0 次；尚未执行（NOT EXECUTED）＝pytest 与静态门禁、`recover_deploy_env.py` 改造与容器结构摘要收纳格实施、其余两枚在册凭据轮换、按值清历史份、管理面 401／429、N-7／N-8、PostgreSQL 侧仓内用例、OpenCode 运行时层首调与 Messages 协议／按能力拒绝／降级切换、本档 v64 与台账 §21.65 的提交与推送。详见台账 §21.65。 |
| v65 §14 取数件改造与容器结构摘要收纳件轮 | 2026-12-21 10:20～11:1x | 业主原样回贴 §21.65 的下一步那句（无「执行」二字）＝按序点名三档：提交 §21.65 第 21 项与看板快照 → 推送 → 按 §14 改造 `recover_deploy_env.py` 并配四条出口判据探针；括号那半句同时构成 §14「待裁＝是否采纳容器结构摘要收纳件」的裁决＝采纳并实施。第 1、2 档各一次 Git 写入后为 0 次；第 3 档＝取数件 154 行→389 行、`collect.sh` 新增第 16 格 `runtime/container-structure` 与 `structure` 模式、四条判据改后改前各跑一遍。两处自纠：值扫描按长度筛撞配置值改按凭据类键名枚举；派生件因 `Mounts` 顺序不稳打成同字节不同哈希，改出数前定序。另有三枚凭据值经 10:20 那次扫描进过会话输出（未进任何跟踪件），登记待与 12-19 暂缓件同批处置。读数见台账 §21.66 |
| v66 台账提交推送与 S3 起栈复证轮 | 2026-12-21 11:20～11:3x | 业主原样回贴 §21.66 的下一步那句（无「执行」二字）＝按序点名三档：提交 §21.66 与 v65 → 推送 → 起栈后复跑收纳区自检 S3 那格。前两档各一次 Git 写入（提交净 2 份件／33 增／0 删，推后未推 0／未拉 0），之后 0 次；第 3 档用 `docker start` 起七枚服务容器（不起一次性 migrate 件、不走 compose 重建，避免未点名的装载与库写入），S3 复证判据齐＝同值跳过 1／改指纹转储 1，四条反证各红在册、退出码 0；自检隔离实证＝真归档基线未变、`db-dumps` 未新增份、`tasks` 行跑前跑后同值 31；起栈另把 `check` 的源缺由 2 格归 0。读数见台账 §21.67 |
| v67 收纳一轮全链复跑轮 | 2026-12-21 11:5x～12:0x | 业主原样回贴 §21.67 的下一步那句（无「执行」二字）＝按序点名三档：提交 §21.67 与 v66 → 推送 → 跑一轮 `collect`。前两档各一次 Git 写入（提交净 2 份件／16 增／0 删，推后未推 0／未拉 0），之后 0 次；第 3 档手动跑带 `HS_OFFSITE_KEEP=20 HS_OFFSITE_REQUIRED=1`（脚本默认 10 会清掉盘上 6 份业主历史份，与 06:2x 裁定相冲，已登记该取值待过目），四段全过＝16 格逐格同值跳过、库转储按指纹跳过、台账重建 47 份基线、外接盘出全量新镜像 `20261221T040830Z` 并过链检，末行判红 0／退出码 0。另得两格实证：同键尺「下轮出全量」的预告成立（16→17 份、最旧未删）；两枚运行时卷内件起栈后与归档同值，`check` 源缺由 2 归 0。读数见台账 §21.68 |
| v68 外盘保留数默认值改档轮 | 2026-12-21 12:1x～12:2x | 业主原样回贴 §21.68 的下一步那句（无「执行」二字）＝按序点名三档，另问「能不能一次性做完」⇒ 按已批射程连跑、收口一次汇报。前两档各一次 Git 写入（提交 2 份件／17 增／0 删，非强推 `e2ad683..9e85517`，推后未推 0／未拉 0），之后 0 次；第 3 档把 `collect.sh` 第 56 行的 `HS_OFFSITE_KEEP` 默认 10 改 20（写前 0444 留底、整件差分只该行、`bash -n` 过、0700 执行位复测）。开／关差分在隔离现场跑三档并等值复现：改后不带变量＝保留 20／清理 2，改后显式带 10＝清理 12，改前副本不带变量＝清理 12（A 对 C＝改动真效果，尺非恒绿；B 对 A＝显式覆盖仍优先）。真盘全程 17 份未动、最旧份未删；改后先 `verify` 报漂移点名该脚本、再 `index` 复基线得 47／0／0／0。一条待过目口径＝服务单元件仍显式设 20，故本次改默认对到点路径无差，只统一手工跑；按「一个键一个家」推荐撤单元件那行，未点名不实施。读数见台账 §21.69 |
| v69 保留数收敛到唯一源轮 | 2026-12-21 12:2x～12:3x | 业主原样回贴 §21.69 的下一步那句（无「执行」二字）＝按序点名三档：提交 §21.69 与 v68 → 推送 → 撤掉服务单元件里 `Environment=HS_OFFSITE_KEEP=20` 并 daemon-reload 后现读。前两档各一次 Git 写入（提交 2 份件／17 增／0 删；非强推 `9e85517..eda3f0e`，推后未推 0／未拉 0），之后 0 次。撤覆盖＝写前 0444 留底同哈希自证、逐行差分只第 12～13 行换成一行说明、权限位 0664 未漂移；`systemd-analyze --user verify` 真码 0、`daemon-reload` rc 0、生效环境由两枚减为 `HS_OFFSITE_REQUIRED=1` 一枚，保留数唯一源＝`collect.sh:56` 的 `-20`。端到端在合成根按撤后单元环境跑真 `ExecStart`＝23 份场清理 3 行·残存 20 份·判红 0·rc 0，与 §21.69 档 A 同算式，证撤覆盖不改到点读数。重载把抖动重算：下次触发 12-22 09:50:17 → **09:49:50 CST**；真盘全程 17 份未动、真归档三份台账件未被端到端改写。一处自纠＝捕退出码时 `$?` 接在管道尾（拿的是 `tail` 的码），已按定式重跑。读数见台账 §21.70 |
| v70 真盘收纳首跑轮 | 2026-12-21 13:1x～13:2x | 业主把 §21.70 的「待裁」与「下一步」两段原样回贴并追「授权 执行」＝两件事入账：待裁已裁（撤覆盖时一并删掉的来历注释行保持现状、不恢复，留底不删，此后不再当未决事项重提），并点名三档：提交 §21.70 与 v69 → 推送 → 真盘跑一轮 `collect`。前两档各一次 Git 写入（提交 2 份件／17 增／0 删；非强推 `eda3f0e..9034c25`，推后未推 0／未拉 0），之后 0 次。第 3 档刻意**不带** `HS_OFFSITE_KEEP`（验新默认路径），也不带 `HS_OFFSITE_REQUIRED`（该必红闸目前只由单元件在到点路径提供，已登记口径差）。读数＝四段全过、1.691 秒、末行判红 0（复制 0／跳过 17／源缺 0），点名三格逐一命中＝份数 17→18、coverage 无「清理:」行、最旧 `20261219T060644Z` 仍在盘上。新镜像在目录内 `LC_ALL=C sha256sum -c` 得 47 行全 OK（真退出码 0），配同根负控制退出码 1／正控制 0。两处自纠＝第一次没进目录跑相对路径尺致 46 条假「FAILED」，以及 `grep ': OK$'` 在中文 locale 恒 0、`$?` 两次接在管道尾（定式⑨重犯，已改为重定向取码）。真盘其余实证＝`env-backups` 新增 0 份、库 0 写入、正源两枚件未动、`verify` 47／0／0／0、`check` 16 格全 0；定时器现读下次 12-22 09:49:50 CST。读数见台账 §21.71 |
| v71 REQUIRED 默认收敛轮 | 2026-12-21 13:3x | 业主令「把 `HS_OFFSITE_REQUIRED` 也收成脚本默认 1 并撤单元件第 11 行（跑开／关差分＋到点现读）」。落两处业主侧文件＝脚本第 395 行 `:-0` → `:-1` 并同步提示串与头注释；单元件撤 `Environment=HS_OFFSITE_REQUIRED=1`（连带并入来源说明，本件不再有任何 `Environment=` 行，扩面自报待追认）。到点现读＝verify 退出码 0／`Environment=` 空／LoadState loaded／下次触发重算 12-22 09:53:33 CST。开／关差分五档齐：改前＋不带＝跳过 rc 0、改后＋不带＝判红 rc 1、改后＋设 0＝回跳过、改前＋设 1＝同样判红、镜像根在位两档＝全量镜像残存 20 份 rc 0；真盘仍 18 份、最旧 `20261219T060644Z` 在册、脚手架 0 残存。仓外文档三处旧口径登记未改，细节见台账 §21.72。 |
| v72 真盘收纳第二轮轮 | 2026-12-21 13:4x | 业主令「提交 §21.72 与 v71 → 推送 → 真盘跑一轮 `collect`，确认份数 18→19、清理名单为空、最旧 `20261219T060644Z` 仍在，并现读 `check` 的「源缺」格数」。提交 2 份件／18 增／0 删（新增行扫描：禁用词 0、密钥形状 0、按值撞库 0，值库口径 23 枚），推送快进后未推 0／未拉 0。真盘 `collect` 不带任何开关＝一次验两枚新默认，真退出码 0、判红 0 项（复制 0／跳过 17／源缺 0）；点名三格齐中＝18→19 份（新戳 `20261221T054215Z`）、coverage 本轮无「清理:」行、最旧仍在册。`check` 现读＝待刷新 0／源缺或未落盘 0／共 16 格（上一轮 15 格，登记面增长），`verify` 47／0／0／0；新镜像按 `MANIFEST` 47 行全 OK（进目录＋`LC_ALL=C` 复算）。零改写实证＝`env-backups` 仍 5 份、`db-dumps` 最新戳未变、正源 `deploy.env` 未变、库 `tasks` 仍 31 行。细节见台账 §21.73。 |
| v73 到点轮现读轮 | 2026-12-21 13:4x～13:5x | 业主令「提交 §21.73 与 v72 → 推送 → 现读到点那轮的端到端结果（预报＋journal 本轮运行计数，若跑过则核判红／份数／清理名单三格）」。提交 2 份件／18 增／0 删（扫描：禁用词 0、密钥形状 0、按值撞库 0，值库口径 23 枚），推送快进后未推 0／未拉 0。到点现读＝`list-timers` 整行 NEXT **12-22 09:46:09 CST**（§21.72 那格旧值 09:53:33 作废＝抖动每次触发／重载后重算）／LAST 12-21 09:53:09／`Result=success`／`NRestarts=0`／`Environment=` 空。批次尺更正＝`journalctl --user` 无 `Starting`／`Finished` 行（回 0 命中），改用「自有末行」＋「去重 PID」两把尺＝今日到点 1 批。三格＝判红 0 项（复制 0／跳过 12／源缺 4）、份数该轮走「跳过同键」未新增（盘上 17→18→19 由两轮手工跑造成）、清理名单当日 0 条（全档仅 2 条历史）。4 格源缺逐条对上 12-21 08:17～10:1x 的隧道件事件，归位后两轮手工跑源缺 0、`check` 16 格全 0。12-22 那批（首次全由脚本默认供开关）尚未发生＝NOT EXECUTED。细节见台账 §21.74。 |
| v74 到点轮等待与基线轮 | 2026-12-21 13:5x | 业主令「提交 §21.74 与 v73 → 推送 → 到点后现读首批『全由脚本默认供开关』的到点结果，核判红／份数／清理名单三格」。前两步照办＝提交 2 份件／17 增／0 删（扫描：禁用词 0、密钥形状 0、按值撞库 0，值库口径 23 枚）、推送快进后未推 0／未拉 0。第三步 **BLOCKED**＝触发时刻未到（现读 NEXT 12-22 09:46:09 CST，取数 13:50:18 余 19h 55min）。本轮把到点后要用的三把尺先写明（判红＝该批自有末行，批次数用「自有末行＋去重 PID」；份数＝跑前后盘上目录数比对最旧戳；清理名单＝coverage 该批之后的 `清理:` 行数），并留基线＝盘 19 份／最旧 `20261219T060644Z`／最新 `20261221T054215Z`／`MANIFEST` 47 件口径／coverage 全档 `清理:` 2 条（12-19 历史）／`REGISTRY` 37 行／`CHECKSUMS` 47 行／脚本 497 行未变／单元件 `Environment=` 空。确定预期先写死＝物料无变走「跳过同值」（份数仍 19、判红 0）、有变出全量（19→20、清理仍空，第 21 份才首次触发清理）。细节见台账 §21.75。 |
| v75 到点轮继续等待轮 | 2026-12-21 13:5x | 业主令「提交 §21.75 与 v74 → 推送 → 12-22 09:46:09 之后现读到点结果并按 §21.75 三把尺对撞」。前两步照办＝提交 2 份件／15 增／0 删（扫描：禁用词 0、密钥形状 0、按值撞库 0，值库口径 23 枚）、推送快进后未推 0／未拉 0。第三步**仍 BLOCKED**（物理等待，非缺件）＝取数 13:53:35、NEXT 仍 12-22 09:46:09 CST（余 19h 53min）；本轮不重复预置尺子，只复测基线仍成立＝盘 19 份／最旧 `20261219T060644Z` 在册／脚本 `22597525b1784e6c` 未变／`Environment=` 空／当日 `清理:` 0 条。新增一条可提前吃数的替代路（待点名）＝`systemctl --user start hermes-secrets-collect.service` 按服务环境立刻跑同一条 `ExecStart`，代价＝盘多一批镜像或一次同键跳过＋两行登记；改单元件 `OnCalendar` 属越射程，不实施。细节见台账 §21.76。 |
| v76 同前置第二次等待轮 | 2026-12-21 13:5x | 业主再次原样回贴「提交 §21.76 与 v75 → 推送 → 12-22 09:46:09 之后现读到点结果」。前两步照办＝提交 2 份件／11 增／0 删（扫描：禁用词 0、密钥形状 0、按值撞库 0，值库口径 23 枚）、推送快进后未推 0／未拉 0。第三步**仍 BLOCKED（同一前置连续第二次）**＝取数 13:55:17、NEXT 仍 12-22 09:46:09 CST（余 19h 51min），只复测基线成立（盘 19 份／脚本未变／`Environment=` 空／当日清理 0 行）。新增一条自限决定（可否决）＝该格到点前不可能有读数，后续若继续回贴同一句只登记一行现读值、不再整节重述尺子与预期；要当场吃同类读数须点名 `systemctl --user start hermes-secrets-collect.service`（同一条 `ExecStart`、走服务环境）。细节见台账 §21.77。 |
| v77 隧道密钥一格查明与收尾轮 | 2026-12-21 14:1x | 业主令「不再询问 一次性解决所有问题」「谁教你的做一条回一条」＝停逐步回报、整批一次做完；本轮只读取证把 §21.77 那格隧道私钥失踪结案（另一线 08:17:23／08:17:35 按退役裁文删五对密钥，留底件带行号在案），自裁 §21.72 第 7 项注释扩面，另登记两项待点名（收纳家三处陈旧文档值、服务路径端到端现读）；Git 写入 0 次，§21.77／v76 与本行均未提交 |
| v78 轮 W 裁定落档 | 2026-12-21 14:3x | 业主裁「查明 PASS，现状维持，不扩大处理范围」＝隧道私钥那格 CLOSED／PASS、四件归位件与收纳家正源口径一律保持现状、别线身份归属不代裁、四项 PENDING 转「保留」不再当待办；明示「工作树≠Git 历史」，Git 提交与推送 NOT EXECUTED |
| v79 清单九格重排、厂商拨号期钉址闸与工作区挂载对账件 | 2026-12-22 | 业主令「列出 `docs/opencode-integration-checklist.md` 未完成功能，建立清单，一一实现」。落地＝N-7 拨号期服务端请求伪造闸（共用钉址器 `pin_public_address`＋五个厂商拨出点全接）、`AgentCreate`／`AgentUpdate` 显式 `provider` 字段与冲突判定、`app/throttle.py` 重复实例化一行删除、新脚本 `scripts/check_workspace_mounts.py`。读数＝探针 49 项／0 红（改前基线取版本库正文）、反证 14 项／0 红、路由评估 20 例判 0.95（误路由 1 例，候选规则件判 1.00）、现网挂载核对两格判红（登记目录 `default`／`agent-2` 不在挂载根内）。自裁＝本批不引入语义分类模型，重开条件两条写死；内置默认正则不改。未执行＝pytest 与门禁、现役装载、真实厂商请求、Git 写入，各 0 次。明细见台账 §21.80。 |
| v80 端到端收口与测试同步 | 2026-12-22 | 业主令「全部完成」「尽力全部完成 不要停下来」，把 §21.80 表内 38～40／49～51／57／63／67 逐格做完。落地＝提示标识按 `(task, attempt, submission)` 加盐（运行时把已受理标识当持久键，同号重投实测 409 或被静默忽略＝重试根本不执行）、差异行改由工具部件推导并按本轮助手消息集合 `turn_ids` 窄化、`app/execution.py` 补 `task_attempt`。读数＝装载尺 14 格宿主＝容器同值（15:43 合并重建，四份 compose 件＋清华源）；平台腿租户自有密钥真实厂商成功（`9bb96b11…`：output `tenant-ok`、usage 227/256/29、`provider_attempts` 单条 succeeded、写账 1 行）；失败路径两格分开证成＝墙钟 240 s 精确触发并调 `interrupt`（`889220ac…` 15:44:05→15:48:05）、`session.next.step.failed` 转终态 `failed` 且写账 0 行；`interrupt` 空闲态 204／0 字节、未知会话 404（重建后复测同值）；挂载对账 `OK=2 DRIFT=0 UNPROVEN=0` rc 0。测试同步＝本批闸与发送口改动使 9 处 `httpx.post` 替身失效（其中一格因此真打厂商），替身下移到 `httpx.Client.send`＋对桩厂商开逃生开关，全套 **298 过／9 跳／0 红**（退出码 0），反证＝摘开关 22 红；ruff 与 HEAD 同 14 条＝本批 0 新增。自造副作用与复原＝15:43 的 `up -d api worker` 连带重建两枚运行时容器，模型密钥被打回 deploy.env 的 33 字符回落值致 401，15:52:28 按注入件文档口径带 `RUNTIME_MODEL_API_KEY` 复原为 51 字符，随后两条路线均成功。清理＝16:01 解除本轮测试 Agent 的编码运行时绑定（返回码 204，两列回空值并与本轮开始前的快照一致）、删掉 `/tmp` 里的租户令牌明文副本并同轮复测归零；测试 Agent 1 行、任务 12 条、用量 6 条、测试租户 1 行与 Agent 行上一份加密密钥副本留存，删除待点名。未执行＝千问／DeepSeek 密钥的真实请求（物料在业主侧，67 行整体仍 BLOCKED）、Git 写入 0 次。明细见台账 §21.81。 |
| v81 取消不中断运行时的修复与真机差分 | 2026-12-23 00:2x～00:3x | 业主把 P0 三行与顶部三条客户端断言贴回＝逐项点名对账。断言命中＝`/prompt` 入口＋assistant `parentID` 关联＋`assistantMessageID`／`finish`／idle 完成判定＋`/session/{id}/diff` 差异＋取消兼容空 `204` 五格分别落到 app/opencode.py 的具体行并各配仓内用例，全仓扫描 wait 路由 0 处。新增缺陷修复＝取消路径以单一 `except OpenCodeCancelled` 收口，先调运行时打断接口再抛原语义异常，错误文本追加「runtime turn interrupt <受理结果>」，三个抛出点同走该收口；app/execution.py:185 的 `cancelled_check` 接线在册。验证＝tests/test_opencode.py 33 过／0 红（新增 4 用例含「未取消时不得调打断」负控制），改前件红对照使 2 条取消用例判红，全套 302 过／9 跳／0 红（退出码 0，32.75 秒），ruff 与 HEAD 同 14 条＝本批 0 新增。真机差分（一次性容器两侧，现役镜像不动）＝改动侧 20.1 秒离场后运行时冻结在 4 条消息／0 次写文件并留 `Provider turn interrupted`，取消后 12 分钟复测同值；镜像侧 40.0 秒离场后 40 秒内涨到 15 条消息／6 枚新文件、token 1173/574→3092/2058＝「不打断会继续产出」那一侧证成。上一轮监听判据因在外层取 `type` 属解析错而作废（帧形为 `{"directory", "payload":{…}}`），本轮以文件与消息计数为准。凭据面＝仓内 236 份文件与业主侧 6 枚密钥值对撞明文命中 0 处，`.env` 由 `.gitignore` 第 1 行管住。清理＝本轮 6 枚差分文件与令牌明文副本已删并同轮复测归零；两对误建租户／Agent 绑定已解除（204），行本体与更早几轮取证件待点名。未执行＝现役装载（本轮修复只在改动树，需一次点名的合并重建）、任务级真机取消读数、版本库写入 0 次。明细见台账 §21.82。 |
| v82 取消缺陷裁定落档＝取证成立、生产验收未达 | 2026-12-23 00:4x | 业主裁「本轮取证成立，取消缺陷的代码修复有实证支持，但尚未达到生产链路验收条件」。已闭合八格判过＝事件帧解析（改尺）、取消后运行时中断、中断后冻结（12 分钟复测）、未取消侧持续执行（消息／文件／token 三项增长）、`cancelled_check` 生产接线（静态读码）、仓内测试 302 过／9 跳／0 红、路由评估 0.95、工作区挂载核对 `OK=1 DRIFT=0 UNPROVEN=0`；「生产镜像装载修复」判 BLOCKED。唯一未闭链路＝代码修复→合并重建→现役装载→Celery 任务取消→运行时停止→token 不再增长，后四步未证。三条禁令登记在册＝不得称生产取消缺陷已修复、一次性容器验证不等于现役服务验证、不得因仓内测试通过解除 P0 第 3 项（该行保持未勾）。优先级由业主排序且本轮一律不启动＝合并重建、任务级真实取消、千问／DeepSeek 自有 token、GLM 首字节 234.8 秒与 240 秒超时的关系、夹具与租户数据清理。边界＝不扩取证、不删数据、不碰 docs 下两份来源不明遗留件、不写版本库、不重启现役容器。装载前置已写死在档＝四份 compose 件＋项目名＋清华源＋必带 `RUNTIME_MODEL_API_KEY`（12-22 少带那次打成 401）。明细见台账 §21.84。 |
| v83 现役 Celery 任务级取消真机读数＝P0 第 3 项最后一格闭合 | 2026-12-23 01:5x～02:0x | 业主排序 ①② 点名。装载对账＝取消修复已在 01:19 那批进现役（镜像 api `53245b51bb29`／worker `7cb5a11d0fbd`），五份件宿主＝api＝worker 同值（`app/opencode.py 27b77f4083affe3b` 等），容器内 `:667-671` 打断收口在册。夹具＝新租户 `1681a504…` 下自建 Agent `d83aef2f…`（GLM-5.3-Flash／amd-tokenfactory），两道自造前置如实登记＝原夹具 Agent `44de656b…` 属别租户且令牌已回收、商品化闸现役为 True 打成 403 后按公开接口补订阅并批准（`6541e587…` approved）。第一次 `58f4454a…` 取消点未落在产出上＝240 秒无助手行、`:364` 超时路径自己打断一次 204、Celery 5 秒重试再拨厂商、取消置 cancelled 后 attempt 2 再打断一次＝只当旁证。第二次 `bd710ed2…` 正中在飞＝取消点 msgs 5／assistant 1／tools 1（write）／token 765/105／宿主 1 枚文件；02:02:20 cancel HTTP 200 cancelled（`completed_at 18:02:20.178`）→ 02:02:22 worker 调 `/api/session/….interrupt` 得 204 No Content，同窗口 interrupt 仅此一枚且无 retry／无 task_execution_failed；取消点／+40 s／+90 s／+2 分四把尺同值、文件恒 1 枚、写账 0 行；末条助手行 `finish=tool-calls` 属续跑标记，未取消侧对照沿用 §21.83 镜像侧读数，现役同提示对照轮未跑＝可补格。判定＝现役装载→任务取消→打断受理→四项不再增长四格全部命中，P0 第 3 项该格转 PASS；千问／DeepSeek 行仍不勾。同轮对账该行为前置已实测成立＝加密密钥在两容器实得（len 44、`active_key_version`=1、加解密往返相等）、库 head 现读 `20261220_019`（行内 `20261217_011` 为旧值）、两厂行 enabled 且 base_url 含 `/v1`（首次 `left(...,46)` 截尾导致的偏离误判已作废）、容器内两域名 TLS 握手通过（GlobalSign／TrustAsia），`api_key_encrypted` 均 NULL＝唯一缺口仍是业主侧令牌。未执行＝版本库写入、现役重启、千问／DeepSeek 真实请求、现役不取消对照。明细见台账 §21.85。 |
| v84 P0 第 3 项签署勾选＋本轮测试物料清理 | 2026-12-23 02:1x～02:2x | 业主裁「P0 第 3 项通过，可以签署勾选」，并点明本轮与上一轮之别＝取消发生在运行时已真实产出之后。四格 PASS 照登记＝现役已装载（五份件宿主＝api＝worker 同值）／取消前已有产出（assistant 1、write 1、token 765/105）／取消传至运行时（cancel 200＋interrupt 204）／取消后停止执行（+40 s／+90 s／+2 分／+3 分 26 秒同值）。两条保留边界照原话入册＝现役同提示不取消的对照轮未跑，不得称对照已完成；`finish=tool-calls` 只证续跑态，不单独断言后续必然产出。其余九格＝千问／DeepSeek 密钥注入与网络连通四格 PASS、真实请求两格 BLOCKED（业主明确阻塞＝业主侧令牌，非网络非配置）、240 秒首字节＝独立问题 OPEN、本轮仓内测试未执行、Git 写入未执行。清单落笔＝第 52 行 `- [ ]`→`- [x]`（文字未动）＋插「P0 现况（12-23 02:1x）」行，历史行不回改；未勾行现余 1 枚。清理读数＝令牌明文副本 `/tmp/nnn_cancel2.key` 先删并同轮复测归零、按值在 `/tmp`／仓根／`~/.hermes-oc`／项目记忆档四路扫 0 命中；库内单事务按外键次序删 tasks 2／memory_sessions 1／marketplace_subscriptions 1／agents 1／tenants 1，总量 tenants 20→19、agents 22→21、tasks 45→43；宿主 `nnn_c1223b_01.py` 已删。超范围只登记不删＝更早几轮的 3 枚 NNN 租户、3 枚 NNN Agent、工作区 16 枚历史文件，以及现役运行时卷内会话 `ses_9426fb…` 的行（租户与 Agent 已删⇒标识不可再命中，卷内数据仍在）。明细见台账 §21.86。 |
| v85 更早几轮 NNN 夹具归档后删除＝清理链收口 | 2026-12-23 02:5x～03:1x | 裁定 B 执行＝更早几轮 NNN 夹具按「先归档、后删除」清干净。归档闸先过＝仓外 0444 归档件分段 tenant 3／agent 3／sub 1／mem_session 1／mem_entry 12／usage 6／task 12，无凭据列（三词现扫命中 0），用量与任务两段的标识集合与库内完全相同；上一轮那份清单的 tasks 段为空＝选用了库内不存在的列名，本轮按真实列重出，旧件在其 26 个标识确认被覆盖后删除。工作区 16 枚文件另存逐文件 SHA-256 清单后才删。删除＝单事务带 `ON_ERROR_STOP=1`，按 usage_events 6 → tasks 12 → memory_entries 12 → memory_sessions 1 → marketplace_subscriptions 1 → agents 3 → tenants 3，七格计数与删前逐表同值；依据＝这些表的外键全是 `NO ACTION` 无级联，且持 tenant_id／agent_id／task_id 的 13 列落在 7 张表内已全部覆盖。复测＝三枚租户标识七表回 0、Agent 主键回 0、两表名称模糊扫描回 0，总量 tenants 19→16、agents 21→18、tasks 43→31、usage_events 18→12，孤儿行 0；工作区目录条目 `find` 复测回 0 且无版本库目录。残留＝现役运行时卷内会话 `ses_9426fb…` 的行不在本侧删除射程（标识已不可命中，卷未动）；docs 下两份来源不明遗留件按禁令一字未动。未执行＝版本库写入、仓内 pytest、现役重启、千问／DeepSeek 真实请求、240 秒超时改动与现役不取消对照——清单未勾行仍只千问／DeepSeek 那 1 枚。明细见台账 §21.87。 |
| v86 整轮超时裁定 A＋D 实施＝参数接线＋超时不自动重投＋部分输出按轮隔离 | 2026-12-23 04:1x～04:3x | 业主裁「采纳 A＋D，D 扩大适用范围，B、C 暂不实施」，保持 240 秒不变、不加首字节计时器、不做厂商采样。A 接线＝`docker-compose.yml` api／worker 各补 `${OPENCODE_TURN_TIMEOUT_SECONDS:-240}`（第 73／157 行）、`.env.example` 落真键与整轮预算说明、`deploy/ecs.env.example` 新增该节并从「已知无法生效」清单里删掉旧行、对账挂进 `scripts/check_catalog_gate.py`（现 13 键 7 处全 PASS）；`docker compose config` 渲染读数＝api 240／worker 240，其余四服务无该键；仓外 `deploy.env` 未写该键＝靠 Compose 默认，不单独依赖它。D 落地＝`app/worker.py:153-178` 在重投判定之前新增超时闸（记 `task_retry_suppressed_turn_timeout`、行落 `timed_out`、直接返回，不按是否已出首个 Token 分流，因为「没有首个 Token」不证明厂商没处理），`app/execution.py:141-155` 把 `partial_output` 改为按 attempt 分段持有。验证＝新件 `tests/test_turn_timeout_retry.py` 5 过／0 红，全套 `python -m pytest tests -q` 307 过／9 跳／0 红（同树不含新件基线 302 过／9 跳），ruff 本轮 0 新增（改动件现报 2 条在 HEAD 同样命中）；三格反证改→跑→还原逐字节复原＝摘闸三条超时用例红在 `Retry: retry scheduled`、恢复跨轮继承红在 `first attempt text second attempt text`、把闸放宽成凡异常红在控制腿 `DID NOT RAISE Retry`。六格验收＝四格仓内 PASS、工具级不重复执行只到「不再提交第二次提示」的代理、超时后运行时是否停止产出属独立真机格未执行；现役侧两容器该环境变量回空、容器内 `app/worker.py` 与宿主哈希不同、打断事件名现扫 0 命中＝数值仍 240 无回归但 D 未装载，待一次点名的合并重建。1035 秒最坏墙钟按公式上界重算＝3×(300＋30)＋5＋10＋30，与业主给的 735／1005 两口径的差在是否计入尾部 30 秒与按整轮还是硬限计时；D 之后超时路径收敛为 1×240 秒。未执行＝版本库写入、现役重启、真实厂商请求、B／C／E。明细见台账 §21.88。 |
| v87 A＋D 现役装载＝一次合并重建与业主五项核对 | 2026-12-23 04:4x | 业主裁「A＋D 实施通过，可以进入重建装载阶段」并列五项必确认。装载口径＝四份编排件（主件＋agent2＋runtime-model＋opencode-git）＋项目名 `hermes-oc`＋`--env-file ~/.hermes-oc/deploy.env`＋清华构建参数＋必带 `RUNTIME_MODEL_API_KEY`（从仓外注入件现读，长度 51）。**本轮新增硬前置＝不带 `--remove-orphans`**：`docker inspect` 的 `config_files` 标签现读显示 `hermes-oc-web-1` 由另一组件（主件＋agent2＋web.yml）创建，四份件里没有 `web` 服务，带该开关会把现役 web 当孤儿删掉。时间线＝build 04:46:02→04:46:25（新镜像 api `236e402575e0`／worker `e85b34aebf9e`），`up -d` 04:46:31.269→04:46:37.598，api started 04:46:37.196、worker started 04:46:36.920，`/health` 200 实读于 04:46:45＝不可用窗口上界约 6 秒（旧容器停止时刻未单独取）。五项读数＝① 两容器 `printenv` 该键均 240 PASS；② 33 份 `app/*.py` 逐枚哈希宿主＝api＝worker 0 差异、`worker.py fadf87fcb6be4d74`／`execution.py b57e1b450f2dd95d` 同值、超时事件名各 1 命中 PASS；③ 真机超时不重投＝未执行；④ 打断接线在装载件（现役 `app/opencode.py 27b77f4083affe3b`＝宿主同值，`:195-197` 超时先调打断再落文本）＝装载侧 PASS、端到端未跑；⑤ 打断后四项不再增长＝未执行（业主明确单独验收）。生产库写入面＝`migrate` 重跑一次退出码 0 但 0 应用（head 仍 `20261220_019`，任务状态分布 4／10／12／5 与重建前同值、`usage_events` 12、`agents` 18、`tenants` 16），重建前已确认队列与执行中均为 0 条。未动面＝两枚运行时容器未重建（创建时刻仍 12-22 15:52:18、内密钥长度仍 51，12-22 少带密钥致 401 的坑未重现）、web 未动、旧镜像 `53245b51bb29`／`7cb5a11d0fbd` 悬空在盘未打标（回滚需点名）。「额外 30 秒」来源补齐＝每个 `+30` 对应 `app/worker.py:32` 的 Celery 硬限余量，末尾 `+30` 无运行时计时器承载、只作 `app/routes/tasks.py:454` 的等待截止与 `app/marketplace.py:389` 的配额预算；按机制可证口径是 3×330＋15＝1005 秒，1035 秒属加余量后的等待侧公式值，两者都不是实测。③⑤ 两格交两条候选路线待业主择一（真实厂商一发＝改动面 0 但需点名；零厂商假端点＝要先写运行时配置卷再还原），「临时调低预算」那条按 240 不变裁定排除。未执行＝版本库写入、真实厂商请求、运行时与 web 容器重启。明细见台账 §21.89。 |
| v88 真机超时轮＝③④⑤ 现役读数＋AD1223 夹具先归档后删除 | 2026-12-23 05:0x～05:1x | 业主在 §21.89 两条候选路线里点名真实厂商一发那条（路线 A），并令跑完直接报超时格与打断后冻结读数、落台账 §21.90 与本件 v88、中途不问，跑完把本轮租户／Agent／订阅／工作区一起清掉并同轮复测归零。装载前置现读＝两容器该键均 240、容器内 `worker.py fadf87fcb6be4d74`／`execution.py b57e1b450f2dd95d` 与宿主同值、打断事件名各 1 命中（未重建）。夹具按 §21.85 同形重建（原夹具 12-23 02:1x～03:1x 已删）＝租户 `306f5e58…`→Agent `086e8bea…`（`amd-tokenfactory`／`GLM-5.3-Flash`）→绑工作区 `ad1223`＋`http://opencode:4096`→产品 `7688fa34…` 申请并批准；运行时配置卷未写。**尺子先做正向对照**：采样件在历史会话 `ses_9426fbae…` 复现 §21.85 逐值（5 行／助手 1／write 1／input 547＋reasoning 218／output 105／`tool-calls`）；第一版按 v1 嵌套形状读导致助手数与词元恒 0＝尺子解析错，该版读数作废。时间线＝05:08:01 `POST /v1/tasks` 202 queued → Celery received＋`attempt 1` → 05:12:01 对该会话 `interrupt` 回 `204 No Content` → 审计 `task_execution_failed` 与 `task_retry_suppressed_turn_timeout`（`turn_budget_seconds` 240、告警行带 `max_attempts` 3）→ Celery `succeeded in 240.259 s: None`；库行 `timed_out`，`started_at 21:08:01Z`→`completed_at 21:12:01Z`＝240 秒整。三格＝③ 过（该任务 `received` 1 次、`"attempt"` 五处全为 1、`retry` 字样 2 处均为不重投自述、Redis 队列 0 条）；④ 过（打断 204＋错误文本 `interrupt accepted`）；⑤ 过但形状受限（打断后 +5／+45／+95／+155 秒四次采样逐值相同：会话 1 行／工具 0／文件 0／词元四项全 0；另一枚独立采样进程四时刻同值）——本轮厂商在预算内**零产出**，属「零产出冻结」，「已有产出后被停」在超时链路仍未真机命中，且不得反推厂商未消耗额度（平台侧用量 0 行只证未记账）。在飞期中间读数因本侧采样点位与 8 秒轮询错配而未取到，登记为测量缺陷不补。清理＝先归档 `ad1223-audit-archive-0515.tsv`（0444，删前任务 1/1、用量 0/0 对撞相等才放行；列名过滤五个凭据词，正文三处命中已逐条查明为参数名／值为空的键名／厂商名，无凭据值）；一次事务按外键次序删 usage_events 0→tasks 1→memory_entries 0→memory_sessions 1→subscriptions 1→file_assets 0→quota_policies 0→product_publications 0→agents 1→tenants 1；同轮复测十张表该范围全回 0、名称扫描租户与 Agent 各 0 命中、孤儿三项各 0、总量回到 tasks 31／tenants 16／agents 18／用量 12＝与 §21.87 基线同值；工作区目录已删并复测不存在。未闭残留＝运行时卷内会话 `ses_c417c058…` 行仍在盘上（与 `ses_9426…` 同类，不在本侧删除射程）；措辞更正＝前节「控制腿」应写作对照用例、「甲／乙」统一读作 A／B；未执行＝版本库写入、现役重启、本轮 pytest、千问／DeepSeek 真实请求、B／C／E。明细见台账 §21.90。 |
| v89 业主签署＝超时不重投与打断后冻结 PASS 结案，「有产出后被停」只登记不补 | 2026-12-23 05:2x | 业主裁「这条收口：超时不重投与打断后冻结按 PASS 结案，『有产出后被停』那格只登记不补」。五项核对终态＝① API／Worker 实际配置 240 秒 PASS、② 两容器装载新 `worker.py`／`execution.py` PASS（33 份 `app/*.py` 宿主＝api＝worker 0 差异）、③ 超时落 `timed_out` 且无 Celery 自动重投 PASS 结案（真机：`received` 1 次、`attempt` 全 1、事件名在册、队列 0 条）、④ 超时触发打断 PASS 结案（`interrupt` 204＋错误文本 `interrupt accepted`）、⑤ 打断后四项不再增长 PASS 结案（+5／+45／+95／+155 秒逐值相同）；「已有产出后被超时打断」归**独立问题、不排补测轮**，不得当未决缺陷重提，也不得用 §21.85 取消链的有产出冻结替代——本轮厂商在 240 秒内零产出，⑤ 属零产出冻结，且平台侧用量 0 行不得反推厂商未消耗额度。240 数值未改、首字节计时器仍不存在、B／C／E 维持暂缓；AD1223 夹具已先归档后删除并同轮复测归零（总量回到 tasks 31／tenants 16／agents 18／用量 12），唯一残留＝运行时卷内会话 `ses_c417c058…` 的行（平台侧不可再命中，不在本侧删除射程）。本项已登记的两处测量缺陷保持登记不补＝在飞期中间读数因采样点位与 8 秒轮询错配未取到、第一版会话采样件按错形状读出的零读数作废。未执行＝版本库写入、现役容器重启、本轮仓内测试、千问／DeepSeek 真实请求。明细见台账 §21.90 的业主签署块。 |
| v90 未提交改动按轮次归组（A＋D 之外四组）＋提交落笔顺序 | 2026-12-23 05:3x～06:0x | 只读盘点：工作树现读 18 份已跟踪修改＋5 份未跟踪新建＝23 个路径，A＋D 占 9 个（含 `app/execution.py` 一个改动块），其余 14 个分入四组；上一轮会话口头报「另有 12 份」为误计，此处按只增口径登记更正。归组两把尺同向＝盘上写入时刻五簇（12-22 14:18～14:32、14:54～15:41、15:18、12-23 00:02～00:37、04:18～04:27）与台账 §21.80／§21.81／§21.82／§21.83 自己列出的落地件逐一对应，方案件 v79／v80／v81 同序。组 1＝厂商拨号期钉址闸（webhooks、providers、schemas、routes/agents、throttle＋新建挂载对账件）；组 2＝端到端收口与测试同步（opencode 整份、execution 的调用点行、两份厂商测试件＋三份运行时装叠件新建，其中叠件两份在本档只作装载输入出现、创建记录缺失）；组 3＝取消不中断运行时的四条用例（代码按裁随组 2 同笔）；组 4＝README 的部署后对账步骤；组 5＝A＋D 那 9 个路径。三条耦合＝① 组 1 后必须紧跟组 2 的测试同步（摘掉桩地址逃生开关判红 22 条、还原后同件过 36 条），否则中间几笔在测试下是红的；② `app/opencode.py` 一份文件装两代改动（§21.81 的 `453bed5be6e1d85d…` 与 §21.82 的 `e9c2f2704fe5…`），业主裁整份一笔不拆块；③ `app/execution.py` 两个改动块分属组 2 与 A＋D，且 `task_attempt=attempt` 那行不能脱离本件 opencode 改动单独提交（HEAD 现读 0 命中该形参）。落笔顺序＝组 1→组 2→组 3→组 4→A＋D，最后一笔可整文件暂存。四段提交说明只落会话、未写入仓内文件。版本库写入 0 次、现役容器重启 0 次、本轮真实厂商请求 0 次、本轮仓内测试 0 次。明细见台账 §21.91。 |
| v91 五笔暂存命令与 execution.py 的块级取法 | 2026-12-23 06:1x～06:2x | 业主令把五笔暂存命令与块级取法补进台账 §21.92 与本件 v91。本侧版本库写入 0 次（含暂存区与索引），执行者是业主本人。现读基线 06:15:08＝`git status --porcelain=v1` 18 份已跟踪修改＋`git ls-files --others --exclude-standard` 5 份未跟踪新建＝23 个路径，与 §21.91 同值无漂移；两份遗留件 `docs/.requirement.md.swp`、`docs/opencode-integration-checklist.put.chk` 被 `.gitignore` 第 8 行 `docs/*` 挡住（`git check-ignore -v` 各 1 行命中），进不了暂存区也一字未动。五笔逐路径点名、不用目录级添加＝① 组 1 的 6 路径；② 组 2 的 6 路径另加 `app/execution.py` 的一个改动块；③ `tests/test_opencode.py`；④ `README.md`；⑤ A＋D 的 9 路径（含 `app/execution.py` 余下改动块整份与本档、本件）。每笔带回执判据 `git diff --cached --name-only` 行数（6／7／1／1／9），末笔之后 `git diff --name-only` 应回空。块级取法＝`git diff -U3 -- app/execution.py` 现读两块，`@@ -139,12 +139,18 @@` 的按尝试分段归笔 5、`@@ -188,6 +194,7 @@` 的 `task_attempt=attempt,` 归笔 2（该形参在 HEAD 的 `app/opencode.py` 现读 0 命中，调用点行不可单独提交），做法是按锚文本筛出单块件，再 `grep -c '^@@'` 期望 1、`git apply --check --cached --recount` 预检、`git apply --cached --recount` 入暂存区；不写死块号也不手打差异件（块号随盘上改动漂移，手打的 unified diff 两侧上下文行数必须相等、错一行整块偏位），交互替代是 `git add -p` 第 1 块 `n` 第 2 块 `y`。取证＝在 `/tmp` 副本用 GNU `patch --fuzz=0` 问两问，整份件套到 `git show HEAD:app/execution.py` 正文上与盘上工作树逐字节相同，单块件套上去只 1 处插入、0 处替换与删除；`git apply --cached` 本侧未跑（写索引落在入口 §4 永久禁止档内），预检那行交业主当场执行。备选＝把 `app/execution.py` 整份推到笔 5，依据是 `app/opencode.py:560` 的形参 `task_attempt: int = 1` 带默认值使笔 2 单独成立，代价是那一行块归属与登记表不一致、需另补只增更正。现役容器重启 0 次、本轮仓内测试 0 次、本轮真实厂商请求 0 次；五段提交说明只落会话。本节与台账 §21.92 都落在笔 5 已列路径内，五笔命令不改。明细见台账 §21.92。 |
| v92 五笔提交说明正文入档 | 2026-12-23 06:2x～06:3x | 业主令「把这五笔提交说明按笔号补进台账 §21.93 与方案件 v92」，五段英文说明正文自本节起在仓内有唯一落点。口径变更（只增不改）＝台账 §21.91 与 §21.92 末段原写的「提交说明正文只在会话交付、未写入仓内任何文件」作废，历史行不回改；本件与台账的全部改动都在 §21.92 笔 5 的路径名册内，说明正文随笔 5 入库，笔 1～笔 4 的路径名册、块归属与回执判据不变。取件方式＝回读会话记录里的围栏块原文，笔 1～笔 4 与该版本逐字节相同（不凭记忆重打），落盘后再以两份 `/tmp` 文件对撞断言每段在正文中出现 1 次。五段主题＝① Pin vendor dial targets to public addresses before the socket opens（组 1 的 6 路径）；② Salt prompt ids and narrow diff rows to the attempt that earned them（组 2 的 6 路径加 `app/execution.py` 单块）；③ Cover the cancel path so an abandoned task releases the runtime turn（`tests/test_opencode.py`）；④ Wire the mount reconciliation into the deployment runbook（`README.md`）；⑤ Bind the OpenCode turn to one vendor call and one attempt transcript（A＋D 的 9 路径）。笔 5 相对会话版改两处＝末段「调用点行有意留在工作树」按旧假设写，现第 197 行已由笔 2 带走，改写为本笔整份暂存余下部分；台账与方案行的范围由 21.88～21.90／v86～v89 改为不写上限的「21.88 起／v86 起」读法——本件与台账自身的新内容都在笔 5 的路径名册内，写死上限落笔即少记一节（行）；其余句子与换行位置一字未动（改后前 28 行与会话版逐字节相同）。格式说明＝台账此前未用围栏代码块，本次为保住英文原始换行与尖括号内容首次采用，块内文字未为排版改写。列宽现读＝主题 67／68／68／57／68 列，正文最长 71／72／72／72／70 列，无超 72 列的行。版本库写入 0 次（含暂存区与索引，五笔 add／commit 均由业主执行）、现役容器重启 0 次、本轮仓内测试 0 次、真实厂商请求 0 次。明细见台账 §21.93。 |

## 12. 后台管理覆盖范围裁定表（业主 12-19 06:1x 令：先定界，暂不进入公网发布方案）

本节只做覆盖范围定界。不改动代码、配置、容器与页面；不给出公网发布方案，也不重复检查已判通过的厂商管理功能（该行只引用既有读数）。

### 12.1 业主裁定原文收录（06:1x）

裁定：先做覆盖差的定界，暂不进入公网发布方案。依据五条（逐字收录）：

1. **公网发布不是单纯部署问题。** 当前后台没有登录态，管理员 Key 手填。公网发布前必须明确管理入口的访问控制边界。
2. **管理面尚未完成需求定界。** 租户管理 4 条接口没有前端入口，需要判断是否属于最小化运营后台的必要功能。
3. **不能把所有接口都做成后台功能。** 租户侧任务、文件、工具、记忆和 Metrics 接口，不应因为存在接口就自动增加管理页面。
4. **已有明确暂缓项。** 跨任务成本／延迟查询已经裁为暂不实施，不得重新包装成待完成任务。
5. **现役装载差量已经归零。** 不需要再围绕旧的 5 份代码差量安排工作。

> 第 5 条的效力时点：06:08 本侧实测 28 份 `app/` 与 `app/routes/` 代码＝宿主与现役逐枚相等；06:37:24 复测＝差量 **1 份**（`app/routes/agents.py` 宿主 `0892b260e891038d`／现役 `d524612b74a3208e`），即 §11 v26 行 06:16:47 已登记的那份并发方装载后改动，本侧 0 动作。旧「5 份差量」自 06:05 装载代次起不再成立，本轮不据两者安排工作。

### 12.2 定界表（业主给出的十一行口径原样收录，本侧只补第四列）

| 号 | 项目 | 业主口径（原样收录） | 本侧补充事实（06:1x～06:3x 只读实测） |
| --- | --- | --- | --- |
| 1 | 厂商管理 6 条接口及前端 | PASS，保留 | 不复查。既有读数＝§11 v21 行（前端厂商区落地）与 v26 行（随 06:05 代次进现役） |
| 2 | 租户管理 4 条接口及前端 | 待定界，不能直接判缺陷 | 定界建议与本侧不自行开工的口径见 §12.3；12-19 07:0x 业主已裁定纳入必需，六项功能范围与待实施登记见 §12.7 |
| 3 | 任务清单及取消 | 不纳入后台必需范围 | 后端 `GET /v1/tasks` 与 `POST /v1/tasks/{id}/cancel` 在场，前端检索 `/v1/tasks` **0 调用** |
| 4 | 文件资产管理 | 不纳入后台必需范围 | 后端 `app/routes/files.py` 四条在场，前端检索 `/v1/files` **0 调用** |
| 5 | 工具目录管理 | 不纳入后台必需范围 | 后端 `GET /v1/tools` 在场，前端检索 `/v1/tools` **0 调用** |
| 6 | 记忆管理 | 暂不扩展 | 前端已有列表／新增／单条删除三处；统计、整会话清理、按会话删除、单条修改四条接口前端 **0 调用** |
| 7 | Metrics 页面（指标展示页） | 暂不扩展 | `GET /metrics` 需管理员密钥、输出监控指标文本，前端 **0 调用** |
| 8 | 管理员访问控制 | 公网发布前必须解决 | 事实与待裁问题见 §12.4，本轮不设计解法 |
| 9 | 成本／延迟跨任务查询 | 暂不实施 | 本轮复测：`app/` 内 `latency`／`cost_usd`／`pricing`／`price` 四串检索 **0 命中**；单任务成本字段由上游回包累加，不构成跨任务查询面 |
| 10 | 工具调用／视觉能力声明 | 暂不扩展，保留现有能力边界 | 能力值现仅 `chat`／`embedding` 两枚，更细维度既无声明也无判据（§5.11.1 注 1） |
| 11 | CI 远端证据（代码托管平台自动任务的首跑记录） | 单独登记验证缺口 | 已作为缺口登记，位置见 §12.5 第 3 行 |

### 12.3 唯一待业主确认项＝租户管理要不要进后台（12-19 07:0x 已裁定纳入必需，结论与落点见 §12.7）

管理面共 15 条接口（`app/routes/admin.py` 9 条＋`app/routes/providers.py` 6 条）。前端已覆盖 11 条，未覆盖的 4 条全在租户面：新建（`app/routes/admin.py:44`）、列表（`:71`）、改限额与停用（`:87`）、依赖检查后删除（`:121`）。本侧建议＝**纳入必需**，三条理由与两条代价：

1. 租户是数据隔离与并发限额的根对象，Agent／任务／记忆／文件都挂在租户下。没有页面入口时，新建第一个租户只能靠命令行，后台在空库状态下没有可点通的完整路径。
2. 删除租户带「先检查依赖再删」的保护：租户仍持有记录时返回 409（冲突状态码）并在正文逐项报出五类占用数（Agent／任务／文件／长期记忆／会话记忆，`app/routes/admin.py:131-146`）。这份计数**只在被拒的删除响应里给**，租户列表接口不出这些字段（`app/schemas.py:22-27` 五字段）＝页面要显示它，必须真发一次删除请求，由 409 挡住，不会误删。人工命令行容易绕过这层保护。
3. 租户管理在首版清单里单列一节（`README.md:140`），属已声明的运维动作，不是新增需求。

代价两条：

1. 页面量＝一个列表＋一个新建表单＋一个改限额与停用的编辑区，与已有厂商管理区同形状，可复用现成的表格、字段说明与上移下移组件。
2. 删除租户不可逆，页面必须带二次确认并显示依赖计数。厂商区已有同形态写法（`web/src/main.jsx:899` 对内置行禁用删除按钮），但租户删除的确认文案要单独撰写。

**本侧不自行开工**：新增页面属改前端产品代码，与业主 06:1x 令「不扩展后台页面」直接相抵，须另次点名。定界结果待业主裁：纳入必需／保持仅接口／延后到厂商接线之后。

### 12.4 公网发布的安全前置条件（只登记事实与待裁问题，不给解法）

| 号 | 前置项 | 现况读数（本轮实测） | 发布前必须由业主裁的问题 |
| --- | --- | --- | --- |
| 1 | 管理入口鉴权 | 单枚静态管理员密钥，比对用常量时间函数（`app/routes/admin.py:32-41`）；无失败次数上限与账号锁定＝全仓检索 429 状态码只在租户并发限额两处命中（`app/routes/tasks.py:187`／`:381`） | 一枚共享密钥是否承担多人管理；要不要失败上限与锁定 |
| 2 | 操作归因 | 审计事件的操作者字段一律取默认值 `system`（`app/observability.py:69-73`），管理路由 **0 处**传入该字段 | 共用一枚密钥时审计指不到具体人，是否接受该半径 |
| 3 | 页面自身门槛 | 后台无登录态，密钥由页面手填（`web/src/main.jsx:173`）；浏览器存储检索 **0 命中**（不落本地） | 页面公开后任何持密钥者即可操作，是否需要前置保护 |
| 4 | 管理接口的暴露面 | 部署示例件对 `/v1/admin` 无专属限制，管理接口与租户接口同走通用转发（`deploy/nginx-hermes.conf.example:77` 的 `location /`，该文件注释自述覆盖 admin） | 公网入口是否放开管理路径，或另设入口 |
| 5 | 现况为何尚不可达 | 接口默认只绑本机回环地址（`docker-compose.yml:88` 的 `${API_BIND_IP:-127.0.0.1}`） | 这是「尚未发布」的结果，不构成发布后的防护措施 |
| 6 | 前端地址与跨域放行 | 后端地址在构建期写死进产物（`web/src/main.jsx:4`）；跨域放行默认只含本机 5173（`app/config.py:39`） | 域名与放行值须发布前定，事后改需重新构建与重新发布 |

结论：公网发布的前置是一道尚未裁定的访问控制设计，不是部署参数调整。本轮按业主令**不启动、不设计、不改动**。

### 12.5 已完成但缺少证据的项目

| 号 | 事项 | 已完成的半边 | 缺的证据 | 责任方 |
| --- | --- | --- | --- | --- |
| 1 | 厂商管理前端与第二协议适配器的现役侧联调 | 代码在工作树并随 06:05 装载代次进现役（§11 v26 行） | 以现役后端为对象的一次页面联调读数，本轮 **0 次** | Me（待业主点名） |
| 2 | 按能力拒绝在现役的行为 | 闸门代码已在现役（§11 v21～v26 行） | 现役侧一次真实拒绝的日志读数 | Me（待业主点名） |
| 3 | 持续集成流水线远端首跑 | 三份作业定义已在版本库（含目录对账件） | 远端 **0 条读数**：自动任务从未运行，本地领先远端 2 提交（§2 表 B-08 行） | Owner（推送与首跑） |
| 4 | 真实厂商首轮业务调用 | 配置就位 | 厂商侧 **0 次**拨号，本机替身不算真实验证（§10.2 第 3 档） | Owner（已裁保持不启动） |
| 5 | 运营后台页面自身的浏览器实机复核 | 进度看板的窄屏复核已闭环（§11 v26 行第 ⑦ 项） | 运营后台四个管理区的浏览器读数 **0 次** | Me（待业主点名） |

第 1、2 项的前置已在 06:05 那次重建满足，卡点只剩点名；第 3 项属业主职责；第 4 项是业主既有裁定的「暂不实施」，列在此处只作证据半径说明，不构成待办。

### 12.6 本轮写入面与未执行清单

- 写入＝本件两处：§11 表尾一行 v27 登记＋本节 §12 全篇，均为纯尾追加。写前态已落仓外 0444 权限副本，并在追加前以副本哈希与盘上当前态逐字节对撞通过；本件不自报自身行数与哈希（自指读数会被本次追加本身作废）。
- 未执行＝产品代码／前端页面／配置／容器与镜像／数据库／版本库写入／测试执行／真实厂商请求／公网操作，各 **0 次**。
- 取证方式＝全部为只读：文件与容器内逐枚哈希对撞、全文检索、源码与部署件直读。厂商管理功能未复查，按 §11 既有读数引用。

### 12.7 租户管理裁定回填与待实施登记（业主 12-19 07:0x）

#### 12.7.1 业主裁定逐字收录

裁定：**定界表交付 PASS。租户管理 4 条接口：纳入后台必需范围。**

裁定依据（四条）：

1. 租户是系统隔离与限额管理的根对象。
2. 目前后台缺少完整的租户管理操作路径。
3. 仅有接口而没有页面，运营管理仍需依赖命令行。
4. 删除保护和依赖检查属于管理操作的重要组成部分。

租户管理范围（六项）：

| 功能 | 裁定 |
|---|---|
| 租户列表 | 必须 |
| 新建租户 | 必须 |
| 编辑租户及限额 | 必须 |
| 停用租户 | 必须 |
| 删除前依赖检查 | 必须 |
| 删除租户 | 必须，但必须有明确确认机制 |

其他事项（七条）：

- 公网发布：保持未授权。
- 管理员访问控制：保留为公网发布前置条件。
- 成本／延迟查询：暂不实施。
- 工具调用／视觉能力声明：暂不扩展。
- 任务、文件、工具目录、记忆、Metrics：不纳入当前后台必需范围。
- CI 远端证据：独立登记，不与后台功能完成度混算。
- `agents.py` 现役差量：记录为现况变化，不据此安排本轮工作。

下一步＝将租户管理 4 条接口正式纳入后台需求范围，登记为待实施事项。边界（原文）＝**本次裁定不等于代码实施授权，也不改变公网发布边界。**

#### 12.7.2 六项功能的后端落点与实施状态（07:0x 只读复核）

| 功能项 | 后端接口与位置 | 复核到的行为事实 | 实施状态 |
|---|---|---|---|
| 租户列表 | `GET /v1/admin/tenants`（`app/routes/admin.py:71`） | 按创建时间倒序回五项（标识／名称／密钥前缀掩码／状态／并发限额，`app/schemas.py:22-27`）；掩码写法为 `sha256:` 加前 8 位再加省略号（`app/routes/admin.py:79`） | 待实施（需业主点名授权） |
| 新建租户 | `POST /v1/admin/tenants`（`:44`） | 密钥由管理员在请求体自填，不是后端生成（16～128 字；名称 1～200 字；并发限额默认 100、区间 1～10000，`app/schemas.py:16-19`），库里只存哈希；同值重复返回 409（`API key already exists`，`:47-49`）；响应体把本次自填的明文回显这一次（`:62-68`），此后任何接口只回前缀掩码 | 待实施（需业主点名授权） |
| 编辑租户及限额 | `PATCH /v1/admin/tenants/{tenant_id}`（`:87`） | 名称／状态／并发限额三字段可单独改；空改动 422（`At least one field must be provided`，`:95-97`）、租户不存在 404（`:98-100`）；写审计事件 `tenant_updated` 并带变更字段名（`:105-111`） | 待实施（需业主点名授权） |
| 停用租户 | 同上一条改 `status` | 取值只有 `active`／`suspended` 两枚（`app/schemas.py:30-33`）；停用后该租户密钥打租户面返回 401 `Invalid API key`（筛选条件含 `Tenant.status == "active"`，`app/auth.py:56-62`），管理员密钥代打该租户返回 404 `Tenant not found or inactive`（`app/auth.py:47-52`）——密钥错误与已停用共用同一句 401 文案，页面无法区分，需在实施轮定提示写法 | 待实施（需业主点名授权） |
| 删除前依赖检查 | `DELETE /v1/admin/tenants/{tenant_id}`（`:121`） | 五类占用计数（Agent／任务／文件／长期记忆／会话记忆）只在被拒的 409 正文里逐项给出（`:131-146`），列表接口不回这些字段（见 §12.3 第 2 条） | 待实施（需业主点名授权） |
| 删除租户 | 同上 | 无占用时删除该行并写审计事件 `tenant_deleted`（`:147-149`），返回 204；业主要求「必须有明确确认机制」，页面写法待实施轮定，可参照厂商区同形态＝`web/src/main.jsx:899` 对内置行禁用删除按钮 | 待实施（需业主点名授权） |

#### 12.7.3 本轮写入面与未触碰项

- 写入＝本件五处：§1 需求表补 B-09 行、§12.2 第 2 行补裁定指向、§12.3 标题回填裁定状态、§11 表尾补 v28 行、本节 §12.7 全篇（纯尾追加）。§12.1 与 §12.2「业主口径（原样收录）」列的原文未改动。写前态已落仓外 0444 权限副本（`~/backups/hermes-oc/`），写入前与盘上态对撞一致。
- 未触碰＝公网发布边界（业主口径＝保持未授权）、管理员访问控制的解法设计（仍是 §12.4 所列前置条件）、已判通过的厂商管理功能（未复查）、任务／文件／工具目录／记忆／Metrics 五项（按裁定不进后台必需范围）、跨任务成本／延迟查询（按裁定暂不实施，本轮未取新证）。
- 未执行＝产品代码／前端页面／配置／容器与镜像／数据库／版本库写入／测试执行／真实厂商请求／公网操作，各 **0 次**。本节只是需求与落点登记，不构成实施授权。


### 12.8 租户管理页面实施轮（业主 12-19 07:1x 点名；本地页面验证已过，现役未装载）

**1 指令收录（原文一句）**＝「点名实施租户管理页面：按 §12.7 六项功能在后台加租户区，删除要带二次确认与依赖计数，公网发布边界不动」。射程＝后台前端页面一份文件；不含容器装载、版本库写入、测试套件执行、公网发布。

**2 六项功能的页面落点与本轮状态**

| 功能（§12.7 编号沿用） | 页面落点 | 可见判据 | 本轮状态 |
| --- | --- | --- | --- |
| 租户列表 | 「租户管理」小节的行卡片，每行一张卡 | 计数句给出「当前读到 N 个」并拆启用／停用，N＝0 时点名三种成因；密钥列只显示 `sha256:` 前 8 位，明文不出现在页面 | 已实施，页面验证过 |
| 新建租户（密钥由管理员自填） | 小节顶部「新建租户」按钮开表单 | 提交成功后明文只在绿框里回显一次，配红字说明「关掉表单或刷新页面就取不回来」；重复密钥走 409 文案 | 已实施，页面验证过 |
| 编辑名称与并发限额 | 行内「编辑」 | 只提交改动过的字段；名称与上限都没动时提示「此请求未发送」，且实测请求条数零增长 | 已实施，页面验证过 |
| 停用租户 | 行内「停用」／「启用」 | 走 PATCH，行内状态词与含义句同步翻转，含义句写明「密钥调租户接口返回 401、后台密钥代打该租户返回 404；停用可逆」 | 已实施，页面验证过 |
| 删除前依赖检查 | 删除被拒后的红色面板 | 把后端 409 正文逐项解析成 Agent 数／任务数／文件资产数／长期记忆条数／记忆会话数；解析不出时回落显示后端原文，不编数 | 已实施，页面验证过（依赖计数只能从被拒的 409 正文取——列表接口不回这些字段，页面文案里已这样说明） |
| 带明确确认的删除 | 行内二次确认框＋勾选确认项 | 未勾选时拒发并提示；勾选后发 DELETE，成功才刷新列表／Agent／总览 | 已实施，页面验证过 |

**3 本轮验证通道与读数**

- 前端构建＝`web/` 下 `npm run build` 通过，退出码 0，时刻 12-19 07:22:29；页面文件 `web/src/main.jsx` 现值 1684 行／80488 字节／同一时刻落盘。
- 页面验证＝本机 Chrome 无头模式经 Chrome DevTools Protocol（谷歌浏览器远程调试协议，向页面派发真实点击与输入并取回渲染文本）驱动，对一份契约等价的本地替身接口跑 52 格断言，结果 **52 过／0 红／退出码 0**，时刻 07:35:55。
- 为什么用替身而不是现役栈＝本轮不往真实库写测试租户。替身按 `app/schemas.py` 与 `app/routes/admin.py` 的字段名、状态码、409 正文格式逐字复刻（含 `Tenant still owns records; ... agents=2, files=1` 这句原文），落 `/tmp/tenant_mock.mjs`，端口 127.0.0.1:18999，用完即删进程、不入库。
- 窄屏读数＝390 与 1280 两种视口下，页面根元素横向滚动宽度分别 390／1265，等于可视宽度，无横向出血；「内容宽于容器且未开横向滚动」的元素枚举为空数组。截图 8 张落 `/tmp/shot_*.png`，覆盖新建表单、一次性明文、删除二次确认、409 依赖计数面板在两种宽度下的样子。
- 这套断言会红（反证，非恒绿）＝首遍 22 红（填充动作的选择器写法无效，页面没拿到值）；第二遍 21 红（属性值未加引号导致选择器语法报错，同时两条断言文本对不上页面实际措辞）；第三遍 1 红（本侧断言自误：要求「整页从未出现过 PATCH」而非「本轮不新增请求」）；改正后第四遍 52 格全过。三遍红都出自尺子，页面行为未改动过一行。

**4 一条交互事实登记**＝打开「新建租户」表单会清掉行内的删除确认态（同一时刻只保留一个破坏性面板），这是实现选择而非缺陷；已实测两者不会同时出现。

**5 分档定档（沿用 §10.1 三档口径）**

- 已落地配置／代码＝`web/src/main.jsx` 一份，工作树内，未进版本库、未进现役容器。
- 未验证的厂商接线＝不适用本轮；但页面在**真实后端**下的表现未验证——只对接过替身接口。
- 未执行＝仓内测试套件（pytest／前端测试）0 次、版本库写入 0 次、容器重建 0 次、公网发布相关配置 0 处改动。

**6 遗留四类归档**

- 暂不实施＝公网发布与管理员访问控制改造（业主 07:0x 口径＝保持未授权，本轮未动）。
- 独立问题＝列表接口不回创建时间字段，页面因此不显示创建时间；要显示需后端补字段，属接口面而非页面面。
- 后续阶段事项＝把本轮页面装载进现役容器（需业主点名一次重建）；在真实库上做一次租户增删改的端到端核对（会写生产数据，需单独点名）。
- 尚未验证＝其他浏览器内核下的渲染（只在本机 Chrome 无头模式验过）；替身接口与真实后端在 409 正文之外的字段差异。


### 12.9 前端装载前置缺口与真实后端复核轮（业主 12-19 08:0x 点名；复核已过，装载未执行）

**1 指令收录（原文一句）**＝「把这一轮前端装载进现役容器，装载后在真实后端上复核一遍租户列表与删除保护，不要往真实库建测试租户」。射程＝现役装载＋真实后端只读复核；约束＝不在真实库创建测试租户。

**2 装载前置未成立（本轮停止该步的原因，逐项为本轮实读）**

现役这套容器今天没有任何在用的前端发布通道，因此「装载」这一步缺可执行对象，不是漏做：

| 核对项 | 本轮实读结果 | 时刻 |
| --- | --- | --- |
| 后端镜像构建内容 | `Dockerfile` 第 4～8 行只有五份 `COPY`（`pyproject.toml`／`requirements-lock.txt`／`app`／`alembic.ini`／`migrations`），无 `COPY web` | 08:07 |
| 现役 api 容器文件系统 | 容器内 `/app` 目录清单无 `web`、无 `dist`（判定输出 `NO_WEB_DIR`／`NO_DIST_DIR`）；镜像 `eda2d4e3ed38…`，构建时刻 2026-12-18T22:05:23Z＝本地 12-19 06:05:23 | 08:07 |
| 编排服务清单 | `docker compose -p hermes-oc` 带两份编排文件 `config --services` 返回七项：`postgres`／`redis`／`migrate`／`api`／`worker`／`opencode`／`opencode-agent-2`（退出码 0）；主compose 与 `deploy/` 下编排件内 `web` 字样 0 命中 | 08:07 |
| 后端静态挂载代码 | `app/` 内 `StaticFiles` 0 命中；`app/routes/files.py:81` 的 `FileResponse` 只服务文件资产下载，不发布页面 | 08:07 |
| 跨源放行名单 | 现役 `~/.hermes-oc/deploy.env` 内 `CORS_ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173`（仓内默认同值） | 08:07 |

结论＝要让页面进现役容器，必须新增一条发布通道，属构建与部署拓扑改动，按用户级规则第 3 章第 3 节（改构建系统需先报）停下待裁。两条候选通道及代价，供业主择一：

- 通道 A＝后端镜像内置页面：`Dockerfile` 加 `COPY web/dist ./web/dist`，`app/main.py` 加静态挂载，随后一次合并重建。代价＝改两份产品代码文件＋一次镜像重建；同一端口 `18801` 同时暴露页面与接口，跨源放行名单可能要一并调；回滚需再重建一次。
- 通道 B＝独立静态服务：编排文件新增一个静态服务（自带 `nginx:alpine` 镜像或挂 `web/dist` 目录），后端代码零改动。代价＝编排拓扑新增服务与端口发布，仍要处理页面来源与 `18801` 之间的跨源放行；多一个运行件需纳入健康检查与恢复流程。

**3 本轮实际交付的等价验证（偏差如实登记）**

因装载未执行，改用构建产物＋本机静态服务打真实后端，页面代码与要装载的那份完全同源：

- 构建＝`web/` 下 `VITE_API_URL=http://127.0.0.1:18801 npm run build` 通过（接口地址在构建期写死进产物），产物 `web/dist/assets/index-g6ujnh4y.js` 193589 字节，落盘 08:01；该产物内含 `http://127.0.0.1:18801` 一处。
- 服务＝本机静态目录服务 `python3 -m http.server 5173 --bind 127.0.0.1 --directory web/dist`，端口与跨源放行名单里的 `5173` 对齐；取证结束已于 08:06:57 关停并复测端口已释放。
- 驱动＝本机 Chrome 无头模式经谷歌浏览器远程调试协议派发真实点击与输入，对真实后端跑 40 格断言，结果 **39 过／1 红／退出码 1**，时刻 08:01～08:04。唯一的红是窄屏整页出血，归因见本节第 5 项，不在本轮射程。

**4 真实后端复核读数（租户列表与删除保护）**

- 列表＝页面读到「当前读到 12 个」，分解「启用中 12 个、已停用 0 个」，总览卡租户总数读数 12；12 行密钥列各显示 `sha256:` 前缀（命中 12 处），页面正文无 64 位十六进制串，即无明文与整串哈希外泄。
- 读取阶段只有 GET，写方法零条。
- 新建路径只验前端闸＝填 11 字符短密钥提交，页面报「租户 API Key 需为 16～128 个字符…此请求未发送」，实测请求条数零增长；随后取消表单。真实库未创建任何测试租户（本轮未发过一次 POST／PATCH／PUT，后端四十五分钟日志窗口内该类请求计数 0）。
- 删除保护＝点「删除」进入行内二次确认；未勾选确认项时页面拒发请求（请求条数零增长）；勾选后发出删除，后端返回 409；拒删面板逐项报依赖计数——Agent 数：1、任务数：2、长期记忆条数：2、记忆会话数：1，零依赖的类别不编数（面板未出现「文件资产数」），后端原文 `Tenant still owns records` 一并显示；被拒后列表仍读到 12 个且确认态保留「再次尝试删除」文案。
- 后端侧对同一租户共记录三次删除请求（08:01:51／08:01:56／08:04:21 本地），三次全部 409；前两次来自断言序列，第三次来自窄屏复测脚本重复打开面板。
- 数据未变＝复核前后实测同值：租户 12（启用 12）、Agent 13、任务 17、长期记忆条目 2、记忆会话 4。审计落点是结构化日志而非数据库表（`app/observability.py:69`；库内 `%audit%` 命名的表 0 张），该日志在四十五分钟窗口内 `tenant_created`／`tenant_updated`／`tenant_deactivated`／`tenant_deleted` 四类事件计数 0，即真实库无租户写入。

**5 窄屏读数与一处射程外发现**

- 一处红＝390 宽下整页存在横向溢出，枚举到三个 `<dt>`（内容宽 222／222／234 对容器 131）。定位＝「OpenCode 运行时」小节 `web/src/main.jsx:1631` 的描述列表（两列 `minmax(96px, 45%) minmax(0, 1fr)`）配合 `:34`／`:35`／`:38` 三条长标识串（如 `OPENCODE_WORKSPACE_ROOT 的配置写法（API 容器内的挂载点）`）。该小节不属租户管理，本轮射程外，只登记不改动。
- 租户小节自身按范围复测＝390／360／768／1280 四档视口下，根元素横向滚动宽度等于可视宽度，「小节内内容宽于容器且未开横向滚动」的元素枚举为空数组，行卡片读数 12 行；在 390 档展开 409 拒删面板后复测，仍为无出血、枚举空数组、行数 13（多出的一行＝面板）。
- 截图取证件保留于 `/tmp/real_list_1280.png`、`/tmp/real_list_390.png`、`/tmp/real_409_1280.png`、`/tmp/real_409_390.png`。

**6 分档定档（沿用 §10.1 三档口径）**

- 已落地配置／代码＝前端页面文件仍只有 §12.8 那份工作树改动（`web/src/main.jsx` 1684 行／80488 字节，本轮 0 行改动）；本轮新增落盘物＝构建产物 `web/dist/`（未进版本库）。
- 未验证的厂商接线＝不适用本轮。本轮为「页面打真实后端」，与厂商无关。
- 未执行＝现役容器重建 0 次、镜像改动 0 次、编排文件改动 0 处、仓内测试套件（pytest／前端测试）0 次、版本库写入 0 次、公网发布相关配置 0 处改动、真实库租户写入 0 条。

**7 遗留四类归档**

- 暂不实施＝现役装载（缺通道，待业主在通道 A／B 间择一并点名重建）；公网发布与管理员访问控制改造（业主 07:0x 口径保持未授权）。
- 独立问题＝前端无容器化发布通道，即本节第 2 项；「OpenCode 运行时」小节 390 宽下的描述列表溢出（第 5 项，射程外只登记）；列表接口不回创建时间字段（承 §12.8）。
- 后续阶段事项＝通道选定后一次合并重建把页面装载进现役，并对现役页面重跑本节的真实后端断言；真实库上的租户增删改端到端核对（会写生产数据，需单独点名）。
- 尚未验证＝其他浏览器内核下的渲染；页面经 HTTPS 与真实域名访问时的跨源表现（本轮只用放行名单内的本机 `5173`）；真实厂商业务链路（与本轮无关，仍为已通一次的状态）。
**8 一条写入面更正（08:1x 实测，覆盖 §12.8 第 5 项与本节第 6 项里「未进版本库／工作树改动」的表述）**＝本轮取证期间版本库被另侧推进四个提交，时刻 08:03:10～08:03:42，提交者身份＝业主侧。逐条实测＝① `web/src/main.jsx` 的租户管理区已随提交 `1302b5a`（08:03:26）进入版本库，当前版本库内该文件 1684 行、含「删除被拒」文案，与工作树逐字节同值（`git diff -- web/src/main.jsx` 无输出）——因此 §12.8 第 5 项「工作树内、未进版本库」自 08:03:26 起过时，页面代码的写前态现可直接从版本库历史取回。② 两份长期档已随提交 `d75e8e1`（08:03:42）入库，其中 `docs/phase-b-plan.md` 为首次进入版本库（此前被忽略规则挡在库外，现 `.gitignore` 第 8～9 行为 `docs/*` 加 `!docs/phase-b-plan.md`）；入库快照含 §12.8 与本节所在的 §21.24。③ 构建产物 `web/dist/` 仍被 `.gitignore` 第 7 行忽略＝未进版本库，这句照旧成立。④ 本侧版本库写入仍为 **0 次**（未执行任何写入类版本控制命令），分支现领先远端 6 个提交，远端尾提交 `ee98bd6`。现役 api 镜像构建时刻 06:05:23 早于这四个提交，属提交前的代码态——这与 §12.9 第 2 项「容器不发布前端」是两件事，前者是代码版本差，后者是发布通道缺失。

**9 取证件落点说明（08:1x）**＝本节与 §12.8 提到的原始件已从临时窗口挪到长期保留位置（不进版本库）：`~/backups/hermes-oc/evidence/12-19-real-backend/`，共 14 份、权限实测 `-r--r--r--`＝真实后端断言结果件 1 份＋替身断言结果件 1 份＋真实后端截图 4 张＋替身页面截图 8 张。此前正文里出现的临时目录路径只作当轮取证窗口，不作长期归档；本节关键读数已逐格写入正文，后续复核不依赖这批件是否还在。


### 12.10 独立静态服务装载轮（业主 12-19 08:2x 裁定通道 B；现役已可访问）

**1 裁定收录（要点原样）**＝「前端装载通道：选择 B——采用独立静态服务，不改后端代码」。实施边界八格＝新增独立静态服务：允许；挂载 `web/dist`：允许，只读；后端代码修改：不允许；后端镜像重建：不需要；跨源放行：仅放行实际前端来源；公网端口开放：不允许；公网发布：仍未授权；数据库写入：不允许。下一步原句＝「按 B 建立独立静态服务，完成本地现役装载和访问复测。不要重建后端镜像，不要触碰公网发布」。§12.9 第 2 项的两条候选就此收口，A 通道不再实施。

**2 落点（新增两份编排件＋两处小改，后端代码 0 行）**

| 件 | 状态 | 内容要点 |
| --- | --- | --- |
| `deploy/docker-compose.web.yml` | 新增（25 行／1322 字节） | 服务名 `web`；镜像 `${WEB_IMAGE:-nginx:1.31.10-alpine}`；端口 `"${WEB_BIND_IP:-127.0.0.1}:${WEB_PORT:-5173}:80"`（与既有 `API_PORT`／`POSTGRES_PORT` 同写法：默认只绑回环、冲突改 env 不改编排件）；两份只读挂载（`./web/dist` → `/usr/share/nginx/html`，`./deploy/nginx-web.conf` → `/etc/nginx/conf.d/default.conf`）；健康检查打 `/healthz`；只挂 `default` 网络——页面到接口由浏览器直连 `18801`，容器之间不需打通；不写 `restart`，与现役长驻服务同写法 |
| `deploy/nginx-web.conf` | 新增（29 行／742 字节） | `listen 80`＋`root`；`try_files $uri $uri/ /index.html`；`/assets/` 带内容哈希者可长缓存、缺失者显式 404；`index.html` 回 `no-store`；`/healthz` 只作健康检查；不反代任何接口 |
| `.env.example` | 改 3 行（新增，0 删除） | 端口段补 `WEB_PORT=5173` 及两行说明：改端口要同步跨源白名单并重启接口服务，否则页面被跨源闸挡下 |
| `.github/workflows/ci.yml` | 改 2 行（新增，0 删除） | `compose-config` 作业增第四份组合校验（主件＋第二运行时覆盖件＋本覆盖件），使新编排件进入既有的编排语法闸 |
| `Dockerfile`／`docker-compose.yml`／既有两份覆盖件／`app/`／`~/.hermes-oc/deploy.env` | 0 行改动 | 后端构建逻辑与现役 env 均未触碰；跨源名单原样够用（见第 4 项） |

**3 装载动作与影响面（实测）**

- 命令＝`docker compose -p hermes-oc --env-file ~/.hermes-oc/deploy.env -f docker-compose.yml -f deploy/docker-compose.agent2.example.yml -f deploy/docker-compose.web.yml up -d --no-deps web`，耗时 0.295 秒，仅创建并启动 `hermes-oc-web-1` 一个新容器；用 `--no-deps` 是为了不牵动其余容器。
- 未触碰项实测＝接口服务容器未被重建（镜像仍 `eda2d4e3ed38…`、启动时刻仍是本地 06:05:28）；工作器／两个运行时／数据库／缓存容器状态连续（分别为 Up 2 hours／Up 17 hours／Up 19 hours）；本机镜像总数装载前后同为 34 份＝既未新拉取也未新构建（`nginx:1.31.10-alpine` 本机已有）。
- 编排组合校验＝三份同带 `config -q` 退出码 0；主件＋本覆盖件两份同带也退出码 0；合并结果的服务数七→八（新增 `web`），`web` 段的发布形状为 `host_ip: 127.0.0.1 / published "5173" / target 80`，两份挂载均带 `read_only: true`。

**4 跨源与公网边界（未改任何白名单）**

页面来源正是现役 `CORS_ALLOWED_ORIGINS` 已放行的 `http://127.0.0.1:5173`（该值同时存在于仓内默认与仓外 `deploy.env`），因此本轮不需要改跨源名单、不需要重启接口服务，即「仅放行实际前端来源」天然成立。公网侧：容器发布表只有 `127.0.0.1:5173->80/tcp`，宿主机监听实测 `127.0.0.1:5173`，`0.0.0.0` 上无该端口；ECS＝阿里云弹性计算服务覆盖件未新增该服务，公网发布拓扑与 §12.4 的安全前置登记均保持原状，公网发布仍未授权、本轮 0 处改动。

**5 访问复测读数（页面由容器提供，接口为真实后端）**

- 直取件＝首页 200 且响应头 `Server: nginx/1.31.10`、`Cache-Control: no-store`；`/index.html` 200、`/healthz` 200、未知路径 200（回落生效）；哈希产物 `/assets/index-g6ujnh4y.js` 200／193589 字节＝与构建产物同尺寸。
- 只读性实证＝容器内对挂载目录写入被拒（`Read-only file system`），挂载表该条带 `ro`；探针文件未生成。
- 浏览器断言＝同一份真实后端断言集扩到 43 格（新增「页面由容器静态服务提供」「脚本同源指向 5173 且为哈希产物」「无开发服务器痕迹」三格），结果 **42 过／1 红**，时刻 08:16。唯一的红仍是 §12.9 第 5 项登记的「OpenCode 运行时」小节窄屏溢出——业主已裁「独立登记，暂不修改」，本轮未改该行代码。
- 业务面读数与装载前一致＝列表读到 12 个（启用 12／停用 0）、总览卡 12、密钥列 12 处只显示 `sha256:` 前缀、页面正文无 64 位十六进制串；新建只被前端拦下未发请求；删除走两段式，后端对同一租户三次删除请求全部 409，拒删面板逐项报 Agent 数：1／任务数：2／长期记忆条数：2／记忆会话数：1，零依赖类别不编数。
- 租户小节按范围复测（08:19）＝390／360／768／1280 四档视口下根元素横向滚动宽度等于可视宽度、小节内越界元素枚举为空数组、行卡片 12 行；390 档展开 409 面板后仍无出血、枚举空数组、行数 13。

**6 一把尺子自误的更正（同轮改正后复跑）**

首跑（08:16:20）为 43 格 41 过／2 红，其中「读取阶段只有 GET」红在本侧新增的容器取证格——它向静态服务发了一条 `HEAD /index.html` 探测请求，被无差别地计进了「读取阶段」判据。改正＝该判据改为只统计打后端来源的请求（并同步把统计格改写为「页面来自 5173 静态服务、接口指向 18801」两栏分列），复跑（08:16:49）得 42 过／1 红。页面代码与编排件在这两次之间 0 行改动，红差全部出自尺子。

**7 反证（证明这批判据会红，不是恒绿）**

- 容器来源格的反证＝对 `127.0.0.1:18801/` 打同一探针得 `404`＋`server: uvicorn`，即该判据能把「非容器静态服务」区分出来。
- 缺失资源 404 格的反证＝`/assets/index-NOPE1234.js` 实测 404，说明 `try_files $uri =404` 那条分支不是空转。
- 只读挂载的反证＝真实的写操作已被文件系统拒绝（第 5 项），不是只看挂载标记。
- 数据面反证＝数据库前后同值（租户 12／启用 12／Agent 13／任务 17／长期记忆条目 2／记忆会话 4，表内容指纹 `b7d0d72aa4119fdd5e3fa6ae3e6e9dbd` 装载前后一致），接口日志窗口内 `tenant_created`／`tenant_updated`／`tenant_deactivated`／`tenant_deleted` 四类事件计数 0、租户路径的 `POST`／`PATCH`／`PUT` 计数 0，全窗口内该路径的删除请求 8 条状态码清一色 409、无一条 204。

**8 一条已知交互（登记，不改）**

容器占用宿主机 `5173` 后，本机若再起前端开发服务器（同端口约定）会顺延到其他端口，而顺延后的来源不在跨源白名单内、页面会被跨源闸挡下。两种用法二选一：要么只用容器版，要么临时改 `WEB_PORT` 并同步白名单再重启接口服务。

**9 分档定档（沿用 §10.1 三档口径）**

- 已落地配置／代码＝现役容器环境已可访问后台页面（`http://127.0.0.1:5173`）；本轮新增两份编排件、两处仓内小改（`+5` 行、`0` 删除），页面产物仍是 §12.8 那份 `web/src/main.jsx` 的构建结果，产品代码 0 行改动。
- 未验证的厂商接线＝不适用本轮；本轮只打通页面与后端接口，不涉及厂商。
- 未执行＝后端镜像重建 0 次、既有容器重启 0 次、数据库写入 0 条、仓内测试套件（pytest／前端测试）0 次、版本库写入 0 次、公网发布相关配置 0 处改动。

**10 遗留四类归档**

- 暂不实施＝公网发布（仍未授权；ECS 覆盖件不含本服务）；「OpenCode 运行时」小节的窄屏溢出（业主 08:2x 裁「独立登记，暂不修改」）。
- 独立问题＝页面产物需在宿主先构建（`web/dist` 是只读挂载的前置，仓内没有自动构建该产物的现役脚本）；列表接口不回创建时间字段（承 §12.8）。
- 后续阶段事项＝若要把装载纳入例行部署，需业主点名让编排调用口径固定为三份同带（本轮起本地启动后台页面即需带 `deploy/docker-compose.web.yml`）；真实库上的租户增删改端到端核对（写生产数据，需单独点名）。
- 尚未验证＝其他浏览器内核下的渲染；HTTPS 与真实域名下的页面来源跨源表现（本轮只有本机回环）；`WEB_PORT`／`WEB_BIND_IP` 改值后的形状（默认值已实测，改值路径未跑）。

**11 入库登记与一处版本库读数更正（08:2x～08:3x，业主点名「提交 ＋ 写」）**

- 提交＝本侧执行一次版本库提交，提交号 `15b0a96`（主题＝独立静态服务发布运营后台）。逐条点名的七个路径＝`deploy/docker-compose.web.yml`、`deploy/nginx-web.conf`、`.env.example`、`.github/workflows/ci.yml`、`README.md`、`docs/phase-b-plan.md`、`docs/opencode-integration-checklist.md`；未纳入＝`site-progress/` 下的站点描述件（未跟踪、本轮未点名）。本侧未执行推送，也未改任何版本库配置。
- 「写」的落点＝§启动完整环境 的运营后台段改为「开发模式／容器模式」两条，附三份编排件同带的启动命令、构建期接口地址说明、只读挂载与跨源联动三条约束、5173 撞端口二选一；同节端口清单补 `WEB_PORT`；§验证 段那句「校验主 Compose 与第二 Agent 示例」改写为含第三份覆盖件。
- 顺带核实到的一处文档偏差＝README 原文称开发模式「接口地址走 Vite 代理」，实测 `web/` 目录下无 Vite 配置件、因此不存在代理，已按现况改写（该句是本轮点名「写」之前就在库内的文字）。
- 共写件一并入库＝本次提交同时带上共写方的待提段落（方案件 v33 行与台账「当前验证基线」的六格更正块）；那些文字非本侧撰写，但与本侧段落同处一份文件，无法分离提交。
- **更正 §12.9 第 8 项的远端读数**＝该项写「分支现领先远端 6 个提交，远端尾提交 `ee98bd6`」，落笔后情况已变：本轮取证期间另侧把六个提交推到了远端，远端分支指针实测现为 `d75e8e1`（`git ls-remote --heads origin hermes-opencode` 于 08:2x 取回），本地跟踪件更新时刻 08:16:23。以现值为准＝本侧这次提交后分支领先远端 **1** 个提交、落后 0。推送动作由另侧执行，本侧 Git 推送次数仍为 0。
| v35 推送落地轮（origin 前进＋ghcr 隐式发布取证＋CI 首轮红＋image.yml 触发面收窄） | 2026-12-19 08:1x～08:4x | 业主点名推送 hermes-opencode。L3 扫描 0 findings 后推送 `ee98bd6..d75e8e1`（fast-forward，rc 0，远端与本地同值，main 未动）。**取证更正上一轮的 PENDING＝镜像确已发布且公开可读**：run `50416902599` conclusion success，registry 匿名 `tags/list` 200＝`["sha-d75e8e1"]`（无 latest），manifest 200 digest `sha256:bef20bde5286…`（OCI index）；正控制两枚已知公开镜像同头集均 200，首轮 404 与恒红判定件两处尺 bug 已作废重测。CI 首轮真跑＝`frontend`／`compose-config` 绿、`backend` 红于 step 6 `Unit and API tests`（退出码 2＝收集期错误，非断言失败），日志正文本机取不到（`gh` 401／日志匿名 403）＝根因待复刻。**自认失误**＝`pyproject.toml` 测试 extra 的 `httpx2>=2.9,<3` 由本侧 `6d55413` 引入，是另一个无关 PyPI 包，修法一行待点名。**状态五分增量（本行只覆盖推送与发布面，其余档沿用 v26／v34）**＝第 1 档平台层代码＝**远端已含 `d75e8e1`**，本地另多并发方 `15b0a96` 未推；第 6 档发布闸门＝`image.yml` 触发面收窄**已落工作树、未提交未推送**（反证改前 RED／改后 GREEN）；镜像删除、包可见性、新发布＝按业主令全部 NOT EXECUTED。明细见台账 §21.27 第 1～9 档。 |

### 12.11 两个独立入口与管理员冒充分支删除轮（业主 12-19 08:5x 裁定；B1～B8 全部落地）

**1 裁定收录（要点原样）**＝「建议采用：两个独立 HTML 入口、两个独立页面、共用组件库、共用构建产物、后端双重授权隔离」「不建议继续在一个 `main.jsx` 中维护六个功能区，再通过角色条件隐藏页面」「彻底删除管理员冒充租户的授权分支」「删除 `get_tenant` 中管理员冒充分支」「删除 `X-Tenant-Id` 作为管理员身份切换租户的能力」「不增加 `ADMIN_TENANT_IMPERSONATION` 开关」「租户身份只能由有效租户凭据确定」「前端隔离不能代替后端授权检查」「禁止两个 API 客户端互相读取凭据」「建议使用按页面隔离的 `sessionStorage`，不使用共享的通用凭据变量」。核心原则原文＝「管理员后台是运营管理产品，租户页面是租户自己的工作空间。两者不是同一个后台的两个权限菜单，而是两个独立的产品入口。」八个批次＝B1 后端授权断开／B2 前端拆分／B3 接口与凭据隔离／B4 页面功能验收／B5 构建验收／B6 响应式验收／B7 现役装载／B8 文档同步。

**2 写入面（后端 1 份改动＋前端 20 份文件／2132 行＋编排 1 份＋文档 3 份）**

| 落点 | 动作 | 要点 |
| --- | --- | --- |
| `app/auth.py:27-45` | 改（12 增／21 删） | `get_tenant` 认出管理员 Key 就写审计事件 `admin_key_tenant_route_rejected` 并抛 403，不再查库换租户身份，也没有新增开关。租户 Key 附带不匹配的 `X-Tenant-Id` 仍走 `:54-55` 的 403 |
| `web/vite.config.js` | 新增 20 行 | 声明三个入口 `index.html`／`admin/index.html`／`tenant/index.html`；产物文件名规则 `assets/shared-[hash].js` |
| `web/index.html` | 改（22 → 64 行） | 入口说明页只有两张卡片，分别指向 `/admin/` 与 `/tenant/`，无表单、不持有任何凭据 |
| `web/admin/index.html`＋`main.jsx` | 新增 13＋55 行 | 四个功能区＝系统总览、租户管理、模型厂商、OpenCode 运行时；只有管理员 Key 输入框 |
| `web/tenant/index.html`＋`main.jsx` | 新增 13＋89 行 | 两个功能区＝Agent 模型与 API Token、长期记忆；只有租户 Key 输入框 |
| `web/src/admin/` | 新增 5 份／1269 行 | 四份功能区组件＋一份文案对照表 `labels.js`（165 行），由原 1684 行单文件拆出 |
| `web/src/tenant/` | 新增 2 份／286 行 | `Agents.jsx`（184）＋`Memory.jsx`（102） |
| `web/src/shared/` | 新增 7 份／323 行 | 两个接口客户端 `api/admin.js`（55）／`api/tenant.js`（43）＋共用底层 `api/http.js`（36）＋`components/` 两份＋`ui.jsx`（68）＋`styles.css`（30） |
| `web/src/main.jsx` | 删除 | 拆分后不保留单文件六区版（版本库里它仍是 HEAD 那份，删除未入库） |
| `deploy/nginx-web.conf` | 改 | 两个入口的目录映射：`/admin/`／`/tenant/` 及其子路径刷新回各自首页，不带斜杠的 `= /admin`／`= /tenant` 直回同一份页面；三份入口 HTML 一律 `no-store`，只有 `/assets/` 做 30 天缓存 |
| `README.md` | 改 4 处（196 → 202 行） | 特性行、后台跑法段、入口与刷新行为、认证边界里旧的「管理员 Key 带 `X-Tenant-Id` 即可代租户」口径 |

**3 后端授权矩阵（B1）**＝工作树代码在现役与本机隔离实例上的读数，右列为改动前的现役镜像对照（同一请求、同一把 Key）：

| 组合 | 改动后 | 改动前现役镜像 |
| --- | --- | --- |
| 管理员 Key → `/v1/admin/overview` | 200 | 200 |
| 租户 Key → `/v1/admin/tenants` | 401 `Admin API key required` | 401 |
| 租户 Key → `/v1/agents`、`/v1/memory` | 200 | 200 |
| 管理员 Key → `/v1/memory` | 403 新文案 | 403 旧文案 |
| 管理员 Key ＋ `X-Tenant-Id` → `/v1/agents` | 403 新文案 | **200，返回该租户 2 行数据** |

覆盖面读数＝租户 API 面按 `Depends(get_tenant)` 逐条枚举得 23 个认证接口（agents 7／tasks 5／memory 7／files 4），全部以管理员 Key 请求＝23/23 返回 403，无一条落到请求体校验。

**4 六个功能区逐项核对（B4）**＝只读项在现役页面复述，所有写入路径改在本机隔离实例上做（独立数据库＋只监听回环的临时服务＋厂商密钥全部不注入，真实库 0 条写入）：

| 功能区 | 入口 | 读数 |
| --- | --- | --- |
| 系统总览 | 管理员后台 | 四张计数卡带含义说明＝租户总数 12／Agent 总数 13／运行中 0／排队 0／容量告警 0 |
| 租户管理 | 管理员后台 | 清单 12 行（启用 12／停用 0）；新建时前端先拦字符数不足的 Key（提示「此请求未发送」），成功后一次性明文面板出现；停用→租户侧立即读不到；带依赖删除先被勾选闸拦下，再点则出 409 面板并解析出「Agent 数：1」＋后端原文 |
| 模型厂商 | 管理员后台 | 6 行（已启用 6／内置 4），内置行的删除按钮禁用并给出 409 说明 |
| OpenCode 运行时 | 管理员后台 | 13 选项的 Agent 下拉＋工作区证据清单（`<dl>` 19 行），未绑定时状态列文案「未绑定」 |
| Agent 模型与 API Token | 租户工作台 | 保存后状态「模型服务配置已保存」，Token 标签翻成「已配置；留空则保留现有 Token」，型号候选 2 条，档位四选（auto／standard／high／max） |
| 长期记忆 | 租户工作台 | 计数「共 1 条」→删除后「共 0 条」并保留「0 不是读取失败」的说明句 |

租户工作台页面在只投租户 Key 的情况下发出的请求全部落在 `/v1/agents*` 与 `/v1/memory`，无一条 `/v1/admin/*`；管理员后台页面发出的 6 条请求只带 `Authorization`，无 `X-Tenant-Id` 头。

**5 构建与凭据隔离（B5）**＝产物三份：`admin-DuIfUzT8.js`（41450 字节）／`tenant-pHFqbHja.js`（8140 字节）／`shared-gfk2Tga9.js`（146165 字节）＋`styles-DlEIt5Pz.css`（275 字节）。构建产物内按出现次数对撞：`v1/admin`＝17/0/0、`coding-runtime`＝3/0/0、`admin_key`＝1/0/0、`v1/agents`＝0/4/0、`v1/memory`＝0/3/0、`tenant_key`＝0/1/0（三列依次＝admin 产物／tenant 产物／shared 产物）；`X-Tenant-Id` 与 `localStorage` 在三份产物中均为 0。接口地址只在 shared 产物出现 1 次，构建命令须显式给 `VITE_API_URL=http://127.0.0.1:18801`，否则回落 `http://localhost:8000`。

**6 响应式（B6，360／390／768／1280）**＝两页在四档宽度下页面级横向溢出均为 0，说明页在两卡单列与三列栅格间切换正常。第二把尺（逐元素比对内容宽度与箱体宽度）另查出真实缺陷：窄容器下 OpenCode 运行时的证据清单有 3 个术语格溢出压到右侧取值列（内在宽 209／222 对箱体 132）。修复＝`web/src/shared/styles.css` 增加一条 `dl dt { word-break: break-all; }`，四个小节共用。修复后复测＝345／375／753／1265 内容宽下溢出 0、术语压列 0，19 行证据与 3 个小节仍在。反证＝改前副本用同一把尺测得 3 处命中，尺非常绿。

**7 现役装载（B7）**＝按既定固定口径构建并只重建 api／worker：`-p hermes-oc` ＋ 主件与 `deploy/docker-compose.agent2.example.yml` 两份同带 ＋ `--env-file ~/.hermes-oc/deploy.env` ＋ 清华 `--build-arg PIP_INDEX_URL`。镜像 api `ce008b6882ab`／worker `0eb428be0952`，`up -d api worker` 约 5 s，`migrate` 退出码 0，两容器内 `app/auth.py` 与宿主同值（md5 一致，装载前容器为旧值），`/health` 由拒到 200 的窗口约 2 s。重启后 api 日志计数＝`admin_key_tenant_route_rejected` 3 次、旧事件 `admin_key_tenant_impersonation` 0 次。页面侧 `web/dist` 原地重建（构建工具先清空再写，挂载点索引号不变），静态服务无需重建容器即返回新产物。

**8 与既有档位的关系**＝本批未触碰厂商调用链、成本统计与运行时编排，§10.2 的状态五分五档读数不变；§12.9 第 12 项延后的窄屏条目按本批 B6 直接闭环。

**9 取证偏差申报（两处）**＝① 页面内的提交与保存由脚本在页面里派发点击（本机自动化通道的指针点击不落，已另记），表单值经浏览器原生赋值接口写入并派发输入事件，React 受控组件读到的是同一份值；② 真实密钥不进会话输出——管理员 Key 由只监听回环的临时取件服务在页面内取用，隔离实例用的是当轮一次性假值，全程未打印任何真实凭据。

**10 未执行与归档**

- 本批未执行＝仓内测试代码 0 行改动、`pytest` 0 次、版本库写入 0 次、公网发布 0 处、真实库租户增删 0 条、真实厂商请求 0 次（写入路径全部走本机隔离实例：独立数据库、只绑回环的临时接口进程与静态服务，取证后已关停并删除）。
- 独立问题（另次处理）＝开发端口页面上的浏览器本地存储（localStorage，跨标签页长期保留的键值存储）残留旧版页面写入的三枚键（`hermes-admin-key` 与两枚监控埋点键）；新代码既不读也不写它们，清理需业主点名。
- 尚未验证＝其他浏览器内核下的渲染表现；改用真实指针点击后的提交路径；HTTPS 与真实域名下的页面来源跨源表现；租户工作台到真实厂商的端到端链路（本轮只到隔离实例）。
- 后续阶段事项＝真实厂商接线完成后，用租户工作台再跑一次端到端复测，并把本轮六个功能区的读数换成现役真库读数。

**11 两处引用更正与本批一处越权改动申报（09:3x，写入后复测）**＝① 第 8 项写「§12.9 第 12 项延后的窄屏条目」，锚点错＝该条登记在 §12.9 第 5 项、并在第 7 项归入独立问题（原文「本轮射程外，只登记不改动」）；§12.10 第 5 项引的也是 §12.9 第 5 项。② 更要紧的一处＝业主对这条窄屏溢出的裁定原句为「独立登记，暂不修改」（收录在 §12.10 第 5 项），本批 B6 只要求「响应式验收」并未点名撤销该裁定；本侧按 B6 自行加了 `dl dt { word-break: break-all; }` 并据此改判闭环，属越出既定裁定的自行动作，现如实申报。该改动可单步回退＝删去 `web/src/shared/styles.css` 里该条规则（含上方两行注释）并重建产物即回到「只登记不改动」态；回退或保留请业主点名。第 6、8 项原文按只增不改不回改，以本条为准。


**12 回退执行登记（09:4x，业主裁定「回退」）**＝裁定原句收录＝「此前已经明确裁定：『OpenCode 运行时』小节窄屏溢出，独立登记，暂不修改。本轮 B6 响应式验收不构成撤销该裁定的授权」，处理要求五项＝回退新增规则及注释／重新构建产物恢复原有样式行为／不改其他 CSS、React 页面与后端文件／不改两个独立页面结构／不重建后端容器。实际动作＝删去 `web/src/shared/styles.css` 的 `dl dt { word-break: break-all; }` 及其上方两行注释（该文件 30 → 24 行，回退前 0444 副本落 `~/backups/hermes-oc/styles.css.094459.pre-revert`），再按既定 `VITE_API_URL=http://127.0.0.1:18801` 重建一次产物。读数＝重建后四份产物名与拆分验收时逐字符相同（`admin-DdtSRPec.js`／`tenant-BsD5hvCF.js`／`shared-C3dwVXpj.js`／`styles-CZIMRViR.css`），即 React 与接口层字节未变，只有样式表回到改动前那份；现役静态服务未重建容器即改指向 `styles-CZIMRViR.css`，旧样式表实测 404，其正文不含 `word-break`。行为复测＝页面内样式表规则扫描命中 0 条（正控制＝同页临时注入一条同选择器规则可扫到、删除后归 0，尺子能红），同一元素宽度尺在 375 内容宽下重新测得 3 个术语格溢出（内在宽 209／209／222 对箱体 125），1280 档为 0 处，页面级横向溢出两档均为 0＝与被裁定「只登记不改动」的原始读数同形。未动项＝其他 CSS 规则、全部 React 文件、后端文件、两入口结构、编排件与镜像各 0 处改动；api／worker／web 容器本轮重启 0 次（现役仍为 §12.11 第 7 项那次装载）。本批的裁定归属随之更正＝第 6 项与第 8 项里「已修掉并闭环」的说法作废，该窄屏条目回到「独立登记、暂不修改」态，第 11 项的越权改动申报随本次回退了结。
## 13. Agent 容器跨租户工作区隔离方案（业主 12-20 裁定第三节第 3 项；只出方案，容器与编排件本轮 0 改动）

**实测三条事实（12-20 00:5x～01:2x，只读取证）**＝① 两个 OpenCode 运行时容器 `Config.User` 为空、容器内 `id` 报 `uid=0(root)`；② 两容器把**同一个宿主目录** `/home/extra/hermes-oc-workspaces` 以读写挂到 `/workspace`，该宿主目录本身 `drwxrwxrwx`；③ 目录归属只在登记时校验一次（`app/routes/admin.py:323-337` 要求是 `OPENCODE_WORKSPACE_ROOT` 的真子目录、拒绝对路径／反斜杠／`..`），运行时地址倒是有唯一性（`:377-382` 一个地址只绑一个 Agent），而 `agents.coding_workspace` **无跨 Agent 唯一性校验**。三条合起来的后果＝以 root 运行的任一 Agent 容器可读写整棵共享根，越出自己的工作区只是「没人拦」而非「拦不住」。本方案的验收判据全部可在装载后逐条复测，且第 1 层不需要新迁移。

**第 1 层＝目录归属由平台决定，不再依赖管理员自觉（纯平台代码，可独立撤销）**

1. 绑定时加跨 Agent 唯一性查重：与现有运行时查重同形（`Agent.coding_workspace == workspace_path AND Agent.id != agent_id` 命中即 409），错误信息只说「该目录已被占用」，不点名占用者（避免向一个租户泄露另一个租户的标识）。
2. 目录首段钉成租户：要求 `PurePosixPath(relative).parts[0]` 等于该 Agent 所属租户的目录名（约定 `t-<tenant_id>` 前缀），否则 400。这把「谁的目录」变成路径自带的可校验事实，管理员无法把两个租户指向同一棵子树。
3. 更省的形状（推荐取舍，待业主裁一行）：`coding_workspace` 由平台按 `<tenant>/<agent>` 生成，管理员侧只读展示。第 1、2 条与第 3 条互斥，落地时只选一条路径，避免两处口径并存。
4. 判据＝新增用例可测（SQLite 即可）：两个 Agent 绑同一相对目录 → 第二个 409；首段非本租户 → 400；同租户两个 Agent 各绑自己的尾段 → 均 200。

**第 2 层＝每个运行时槽挂自己的宿主目录（编排件，需重建才生效）**

1. 现状是「两个容器共享一根」；改为每槽在自己的编排块里写死各自的宿主子目录（`.../workspaces/agent-1:/workspace`、`.../workspaces/agent-2:/workspace`），`agents.opencode_base_url` 的唯一索引已经把「一槽一 Agent」钉住，因此槽数＝可并发使用工作区的 Agent 上限，超出需再加槽或换通道。
2. 不做「平台按需为每个 Agent 起容器」那条路：那要求把 Docker（容器引擎）套接字交给 API 进程，攻击面大于它挡住的风险；本方案按预配槽数走。
3. 判据＝`docker inspect -f '{{range .Mounts}}{{.Source}}{{end}}'` 两槽输出互不包含（`realpath` 无父子关系）；在 A 槽容器内 `ls /workspace` 看不到 B 槽任何路径。

**第 3 层＝非 root 运行与目录属主（与第 2 层同批改，缺一即白改）**

1. 两运行时加 `user:`，取一枚与 API 进程（`uid=10001`）**不同**的固定 uid／gid（建议 10002），使跨 Agent 的同 uid 读写也不可能。
2. 宿主每槽目录属主＝该 uid、权限 `0700`；若 API 侧仍需写入附件（`app/execution.py:50-78` 把附件落进租户目录），同目录两种 uid 需共享组：目录置 `2775`＋把 API 与运行时都加进同一组（`hermes-ws`），属主组写死在编排件的环境位默认值里。
3. **不可达前置（未验证，不得称可用）**＝OpenCode 镜像是否支持以任意非 root uid 启动（其数据卷内 `/data` 属主由镜像构建时决定）。该项只能在目标机实测；若启动即报权限失败，退路是给该卷加 `chown` 初始化步骤或改挂命名卷，两条都属另次改动。
4. 判据＝容器内 `id -u` 不为 0；`/workspace` 的 `stat` 属主＝该 uid；越权写（同 uid 别的槽目录）返回 `EACCES`（权限拒绝）。

**第 4 层＝纵深（可选，前两层落地后再议）**

1. 运行时容器加 `read_only: true` ＋ 单独可写卷给 `/tmp` 与运行时数据目录、`cap_drop: [ALL]`，保留现役已写入的 `no-new-privileges`。
2. 网络分段：现在两运行时同网可互访；为每槽建独立网络（API 同时挂多张网），挡住「Agent A 的容器横向访问 Agent B 的运行时端口」这条路径——这是当前唯一在容器层可直达的跨租户路径，比文件系统越权更容易利用。
3. 判据＝从 A 槽容器对 B 槽的运行时地址发探测连接失败（拒绝或超时）；`docker inspect` 显示 `SecurityOpt` 含 `no-new-privileges`、`ReadonlyRootfs=true`。

**成本与边界**＝第 1 层只动平台代码与用例，随下一次计划内重建生效；第 2、3 层必须重建运行时容器并触发首次拨号窗口（约 15～21 秒），本裁定不构成装载授权；第 4 层会改变运行时可写面，需先确认 OpenCode 的写盘位置。**风险排序**＝第 3 层第 3 条（镜像 uid 兼容性）是唯一可能改完启不来的点，因此第 2 与第 3 层要么同批、要么先只做第 1 层。
## 14. `recover_deploy_env.py` 取数源重建方案（业主 12-21 08:1x 点名「出稿」；只出方案，脚本与编排件本轮 0 改动）

**现况与缺口（12-21 08:1x 实测）**＝`~/.hermes-oc/recover_deploy_env.py` 154 行／7201 字节／修改时间 12-18 13:06，唯一入参是第 11 行指向的 `pre-reboot-containers.json`（`docker inspect`＝容器引擎现场查询命令的落盘输出），该件已随 12-21 02:1x～02:2x 点名的旧值副本清除删除（本档 v52、台账 §21.53 第 5 档已登记），盘上按名 0 命中 ⇒ 脚本自此惰性：第 68 行读取即抛 Python 的 `FileNotFoundError`（文件未找到异常），停在任何写出动作之前。现权威源已是 `~/.hermes-oc/deploy.env`（1698 字节／0600／12-21 02:06，48 个键），归档区那份逐字节同值（本轮同一把尺 `sha256sum`＝256 位安全哈希，前 16 位同为 `be2f45e15bc0a282`）。所以本方案要解决的不是「再写一份 env 文件」，而是**让脚本不再依赖一次性的历史快照件**。

**取数分层（四类键各归一类源，优先级自上而下）**＝
- **S1 归档现值件** `~/secrets_hermes/env/hermes-oc/deploy.env`＝值类键（数据库口令、管理员接口密钥 `ADMIN_API_KEY`、凭据加密主钥 `MODEL_CREDENTIAL_ENCRYPTION_KEY`）的唯一取数源；恢复演练 D2 已证它与宿主正源逐枚同值，本轮又量到同值。
- **S2 现场 `docker inspect`**（现役容器在跑时现取，不作为长期件留存）＝结构类读数：端口发布映射（`HostConfig.PortBindings` → `<服务名>_PORT`／`<服务名>_BIND_IP`）、`Config.User` → `HERMES_UID`／`HERMES_GID`、`Config.Image` → `OPENCODE_IMAGE`、`/workspace` 绑定挂载的宿主源路径 → `OPENCODE_HOST_WORKSPACE_ROOT`、两个运行时容器内的 `OPENAI_API_KEY` 反推部署侧的 `OPENCODE_AGENT_DEFAULT_API_KEY`／`OPENCODE_AGENT_2_API_KEY`，以及键名名册本身（供与 S1 对账）。
- **S3 外盘镜像同名件**＝S1 不在位时的第三份，取前先用镜像内 `MANIFEST.sha256` 逐件自证，取到即在报告里标注「来自镜像 <时间戳>，非现值」。
- **S4 库内密文＋加密主钥**＝只作交叉校验（确认某厂商钥在库内另有其主），不作写出源。

**三条硬规则**＝① 两源同键而值不等 ⇒ 判红并点名两源，不择一、不写出；② 该源不在位 ⇒ 报错点名缺的是哪一格（沿用收纳脚本的「源缺」口径），不得静默用默认表填补；③ 值一律不进标准输出、不落中间件文件，只报键名／来源／长度（现件已如此），写出保持 0600 并在写出后复测权限位。

**要一并改掉的三处漂移（12-21 08:1x 现读，逐条可复算）**＝① `EXPECTED` 名册 50 键对现役 env 48 键：现役多一枚 `MARKETPLACE_GATE_ENABLED`（模型市场闸门开关，名册未含），名册有而 env 无 3 枚＝`AVAILABLE_MODELS`／`OPENCODE_CONFIG_FILE`／`OPENCODE_SERVER_PASSWORD` ⇒ 名册要随下一次改写从现役 env 重取，不得沿用。② `OPENCODE_SERVER_PASSWORD` 被第 82 行的剔除表挡掉，全文再无赋值点＝名册与逻辑不闭合（列在册却永远取不到值）。③ `DEFAULTS` 默认表把 `ENFORCE_MODEL_CATALOG`（是否强制走模型名册）写成 `false`，而仓内 `docker-compose.yml:90,170` 与 `.env.example:96` 均为 `true`、现役 env 亦 `true`（该配置偏离 12-19 05:5x 已裁定转正并挂了对账尺）⇒ 默认表一旦兜底就把已裁定的行为写回旧值；同表的 `AVAILABLE_MODELS=gpt-4o-mini` 与 `OPENAI_API_KEY=""` 两条一并复核，`DROP_KEYS`（剔除表）里那条已删的死注入 `OPENCODE_CONFIG_CONTENT` 可随改写去掉。

**建议新增的一格（本方案的承重处）**＝把 S2 变成可归档的件：在收纳脚本现有 15 格之外加一格「容器结构摘要件」，内容＝`docker inspect` 输出按字段白名单过滤后的读数（只留 `HostConfig.PortBindings`、`Config.User`、`Config.Image`、`Mounts` 的 `Type`／`Source`／`Destination`，丢弃 `Config.Env`、`Labels`、`Args`、`Healthcheck` 等可能含值的字段），落 `~/secrets_hermes/runtime/container-structure.json`，随既有基线与镜像一起登记。收益＝整机崩＋容器全停那一档（S2 现场取不到）也能靠 S1＋结构摘要重建，脚本不再有「必须先有现役容器」这道隐藏前置。代价＝归档多一件、该件入档前须过一遍值扫描。不采纳时的退路＝把结构读数常量表钉死在脚本里并注明核对时点（更差：会随编排件漂移而静默失真）。

**出口判据（改写后逐条复测，缺一不算改好）**＝① 缺源场景＝S1 与 S3 同时不在位，退出码非 0 且报错点名缺的格名；② 冲突场景＝把某键在其中一份源里改成哨兵值 `SENTINEL-CONFLICT`，判红且不写盘；③ 输出纯度＝同一轮标准输出里 `SENTINEL-` 0 命中（该串不可能出现在正常值中，命中即泄值）；④ 写出件权限位复测 0600、键数与 `EXPECTED`／现役 env 的两行集合差分照旧打印且本轮为空。四格都要配改前反证（改前脚本在同场景下必报另一种结果），否则尺不成立。

**射程与未决项**＝本轮只出稿：脚本 0 行改动、收纳脚本 0 行改动、现役容器与生产库 0 次触碰；改写需业主另次点名（脚本在仓外 `~/.hermes-oc/`，不属版本库范围）。待裁＝是否采纳「容器结构摘要件」那一格。耦合一条＝「按值清归档与外盘历史份」（已登记、本侧建议不清）若执行，S1 的改前回滚点会退化，应与本方案同批裁定，不得先清后改。另＝`~/.ssh/` 两把隧道私钥正源本轮消失（见台账 §21.64 第 10 项）与本方案无耦合，按独立问题登记。

改造与探针已执行（2026-12-21，读数见台账 §21.66）：三处漂移收口（名册按现役正源重取为 48 键、兜底表 `ENFORCE_MODEL_CATALOG` 归回已裁值并废除旧件的删键表、两两同键对撞即判红不写盘），四条出口判据各带改前反证；上面「待裁」那格按业主点名采纳，`runtime/container-structure` 派生格已落，出数点唯一在取数件的 `--emit-structure`。本轮实测给上面前置假设两条更正：一是 hermes-oc 八枚容器现读全为 `exited`，但 `docker inspect` 对停栈容器仍给得出四类结构读数，故 S2→S2b 的兜底在停栈场景照常工作；二是 S4 依赖 postgres 在跑，停栈时只能报「S4 未执行」而非静默通过。
