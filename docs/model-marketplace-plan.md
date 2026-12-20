# 模型广场需求唯一源与设计文档

> 本文件是「模型广场」这个主题的唯一设计源（Owner 2026-12-19 裁定项「裁-6」选 a：新建本文件，不追加进既有两份共写档）。
>
> 当前进度＝M0（设计文档编写）已完成，M1～M6 一律未开工、未获授权。本文件内所有表结构、接口、页面均为**设计口径**，不代表盘上已有对应代码；每个单元的真实状态集中在 §9 状态台账里，只有三档：代码就绪／未启用／已可达并验证，本文件全部条目落在「未开工」。
>
> 取证基线＝2026-12-19 09:58:55 的只读实测（仓内符号、主机资源、端口占用、在跑容器）＋当日对 HiMarket（一个开源的模型社区门户项目，即 Owner 给的参考素材主体）仓库与官方文档的独立核验。Git（版本管理工具）提交由 Owner 本人执行，本文件不入库由执行者代办。

## 0 术语（一词一物，后文按此指代）

| 术语 | 本文所指 | 不是什么 |
| --- | --- | --- |
| 模型广场 | 面向使用方的模型目录＋申请审批＋用量查看这一整套新增子系统 | 不是新的一套模型服务商登记，也不是第二个模型调用入口 |
| 产品（`model_products` 一行） | 「某个厂商的某个型号」上架后带展示信息与单价的那条记录 | 不是模型厂商本身，也不是 Agent |
| 发布（`product_publications` 一行） | 把某产品对某个可见范围打开的动作记录 | 不是订阅，也不授予调用权限 |
| 订阅（`marketplace_subscriptions` 一行） | 某租户与某产品之间的使用关系及其审批状态 | 不是凭据，不携带任何密钥 |
| 配额（`quota_policies` 一行） | 某租户在某产品上按周期的用量上限 | 不是并发上限（并发仍只有 `Tenant.concurrency_limit` 那一条） |
| 用量事件（`usage_events` 一行） | 一次模型调用落下的词元（token，模型按字计费的最小计数单位）与耗时记录 | 不是账单，不做出账 |
| 平台层服务商（Hermes Provider） | 既有 `ModelProvider` 那套平台侧模型服务商登记 | 与本主题之外的 OpenCode Provider（运行时层模型接口配置）互不引用，两层名称沿用 12-18 18:0x 既定口径，本文件不引入第三层 |

## 1 目标、范围内与范围外

**目标**：把现在的「厂商配置清单」升级成使用方看得见、点得着、算得清的模型广场——目录（有哪些模型、能做什么、多少钱）＋申请与审批（谁能用）＋计量与配额（用了多少、还剩多少）。

**范围内（M1～M6）**：产品元数据与上架关系；租户申请与管理员审批；按周期的配额上限与超限拦截；每次调用的词元数与耗时落库；广场只读入口 `/marketplace/`；管理员侧的上架、审批、用量看板。

**范围外（本主题永久不做，除非另裁）**：计费出账与发票；多门户域名与门户定制；模型评测排行榜；私有化推理部署（vLLM，把模型跑在自己机器上的开源推理服务）本身；对外公开注册；虚拟接口密钥的签发与吊销（见「裁-3」）；任何外部模型网关（见「裁-2」）。

## 2 现状证据（只读实测，逐条给检索口径）

### 2.1 仓内已有、广场直接复用

| 能力 | 位置（按符号定位，不用行号） | 对广场的意义 |
| --- | --- | --- |
| 厂商与型号目录（现役库 6 行／14 列） | `app/models.py` 中的 `ModelProvider`；迁移 `migrations/versions/20261218_012_model_provider_registry.py` | 目录的唯一源已存在，广场只引用不复制 |
| 管理员侧厂商增删改查 | `app/routes/providers.py` 中前缀为 `/v1/admin/model-providers` 的 `router`；出参函数 `_out` 只回报「密钥是否已配置」，不吐密文 | 上架页直接接这套接口，不新建第二条写路径 |
| 面向使用方的型号清单接口 | `app/routes/models.py` 中的 `list_models`，数据由 `app/providers.py` 中的 `model_catalog_refs` 生成 | 广场目录在该函数上扩，不另建目录生成器 |
| 命名空间型号引用的解析与拼装 | `app/model_ref.py` 中的 `parse_model_ref`／`compose_model_ref` | 产品表存单个型号引用串即复用现口径 |
| 路由与降级 | `app/routing.py` 中的 `select_model_route`；`app/providers.py` 中的 `attempt_chain` | 平台层已承担模型网关职责，这是本文件选型的决定性事实 |
| 双协议适配器 | `app/providers.py` 中的 `_openai_chat` 与 `_anthropic_chat` | 广场不需要额外的协议转换层 |
| 用量累加与厂商归因 | `app/execution.py` 中 `usage` 的累加段与写入 `provider_attempts` 的段；`app/opencode.py` 的直通用量段 | 用量事件表有现成写入点，禁止另起第二条计量路 |
| 租户接口密钥（管理员生成、哈希存储） | `app/routes/admin.py` 的密钥生成段；`app/auth.py` 中的 `_bearer_credentials` 与租户校验 | 「裁-3」选 a 的落点：广场沿用这枚租户密钥，不发新凭据 |
| 唯一既有限额 | `app/models.py` 中的 `Tenant.concurrency_limit`，校验在 `app/routes/tasks.py` 的入队段 | 配额拦截与它同层实现，复用同一处闸门形状 |

### 2.2 全库缺口（新建子系统的依据）

- 按 `price|pricing|quota|subscription|metering` 在 `app/models.py` 与 `migrations/` 全文检索：**0 命中**。
- 全库表数（按 `grep -rn create_table migrations/` 与库内实读两口径对撞）：**7 张**，无任一张用量／订阅类表。
- `app/main.py` 中的 `metrics` 端点只出任务／租户／Agent 三类计数，无词元与成本计数。
- 按「模型广场／HiMarket／Higress（人工智能网关，即把模型调用集中转发并治理的那一层）／LiteLLM（一个把各家模型接口统一成一份配置的开源代理）／API 网关（后端接口的集中转发层）」在 `docs/` 检索：**0 命中**；全仓唯一相近串是 `app/providers.py` 中某个阿里云主机名标签。
- `deploy/` 下现有 nginx（本机用的反向代理与静态文件服务）配置件均为普通反向代理，无模型语义的路由件。

结论：广场不是给现有页面加一个菜单，而是新增一套表＋一组接口＋一个入口。

### 2.3 主机闸门（采集时刻 2026-12-19 09:58:55）

| 项 | 读数 | 对方案的影响 |
| --- | --- | --- |
| 可用内存 | 7 727 572 kB（约 7.37 GiB） | 路线 A 的现实下限约 8 GiB，本机放不下整套外部栈 |
| 根分区 | 总 432 GB／已用 385 GB／余 25 GB（95%） | 任何新增大体积镜像都需 Owner 先腾盘；执行者不清理他人镜像 |
| 容器镜像（Docker，本机用的容器引擎） | 共 76 枚 11.71 GB，可回收 10.69 GB | 同上，回收动作归 Owner |
| 已占端口 | 3306／5173／6379／8080／15434／18801 | 5173 与 8080 正被本项目的 web 容器与其他进程占着 |
| 空闲端口 | 5174／5175／8001／8081／8082／8848 | 路线 A 需要额外发布端口；路线 B 复用既有 5173 的 nginx，不新增端口 |
| 在跑容器 | `hermes-oc` 六件套＋web 与两台外部项目的容器共存 | 广场页面必须挂进现有 `hermes-oc-web-1`，不能再开一个站点服务 |

### 2.4 对参考素材的核验更正（当日抓取 HiMarket 仓库主分支 `19fd752`／发布 v0.8.3）

1. 管理后台端口实际默认 **5174**；素材写的 5175 出自官方部署文档表格，与仓库 `HIMARKET_ADMIN_PORT:-5174` 相抵，属文档陈旧。
2. 可观测**不强制**依赖阿里云日志服务（SLS，阿里云托管日志）：存在全开源的落库路径（配置键 `OBSERVABILITY_LOG_SOURCE` 取 `DB`，配 `db-log-pusher` 插件与 db-log-collector 服务，仍写 MySQL（一种开源关系数据库，与本仓现役的 Postgres 不同家））；数据源未配置或查询失败时自动返回空数据——素材把「推荐」写成了「必须」。
3. 无官方资源下限数值；由其 `deploy/docker/install.sh` 内置预设反推：最小档＝服务端 1 核／2 GiB ＋两个前端各 0.5 核／512 MB，限额合计约 3 GiB，尚未计 MySQL／Nacos（配置中心）／Higress（外部模型网关，即把模型调用集中转发的那一层）／Redis（内存缓存服务）／sandbox（沙箱服务，用来跑不可信代码的隔离容器，该服务在编排文件里无 profile 标记——即没有可整体关停的分组标签——关不掉）；Kubernetes（容器编排平台）部署件默认还要 MySQL 与 sandbox 各 50 GB 存储。
4. vLLM 无原生适配类型，只能走 ai-proxy 的 OpenAI 兼容自定义地址入口——素材的「原生支持」不可证。
5. 许可：许可证正文逐字为 Apache 2.0（一种允许商用、要求保留声明的宽松开源许可），但代码托管平台的自动判定为 `NOASSERTION`（平台未能识别许可），且另有 NOTICE 文件（宽松许可里要求随产品一并交付的声明件）；若要把它引入交付物需 Owner 或法务先看该声明件的义务。
6. 该项目的账号面是自建一套（`Developer`／`Consumer`／`ConsumerCredential`／`ProductSubscription`／`Portal`／`RevokedToken` 六类表），数据库方言固定 MySQL，无 PostgreSQL（一种开源关系数据库，即本仓现役用的那种）支持记录；与本仓 Postgres 并存即两套身份。
7. 未结缺陷（该仓库开放议题）：直连网关流量不计入看板（#292）、第三方登录强制与字段映射（#353／#364）、企业目录接入未实现（#156）。

## 3 三条路线对照与选型结论

| 路线 | 做法 | 代价 | 状态 |
| --- | --- | --- | --- |
| A 旁挂 HiMarket 整套栈 | 起 7 个容器（Java 后端＋自己的 MySQL＋Nacos＋Higress＋前端两枚＋沙箱），把现有厂商行导入它 | 强制多一套 MySQL 与一套账号体系；Higress 的路由与平台层路由成为同一职责的两个权威；本机内存与磁盘不满足；目录需在两套库之间手工同步 | **未选** |
| B 仓内自建薄广场 | 目录仍以 `ModelProvider` 为唯一源，新增五张表，用量写入接在既有 `usage` 汇总段，页面按既有拆分方式再加一个独立入口，转发层继续用现有 nginx | 目录页与审批流需自建（M1～M6）；不带多模型对比场这类现成玩法 | **已选（Owner「裁-2」选 a＝不引入外部数据面）** |
| C 只借外部数据面 | 引入 LiteLLM Proxy（核心为 MIT——允许商用与再分发的宽松开源许可——需 Postgres 存虚拟密钥）或 one-api（MIT，支持 Postgres）专管虚拟凭据与配额 | 仍多一个进程与一份凭据库；两者自带路由与降级，与 `select_model_route`／`attempt_chain` 重叠；new-api 为 AGPL（强传染性开源许可，嵌进自研交付物有义务风险），排除 | **未选** |

选型理由三条：平台层已完成「厂商目录＋双协议适配＋路由＋降级＋厂商归因」，外部栈价值的一半对本案是重复；12-19 刚落的「管理员／租户两个独立入口＋后端授权断开」是本项目最硬的资产，旁挂独立账号体会把它重新打穿；本机资源撑不起路线 A，硬上只能另开机。A 保留为日后确需外购门户界面时的升级路径，B 的表结构与之不冲突。

## 4 设计

### 4.1 组件与职责边界

| 单元 | 只做这一件事 | 怎么用 | 依赖 |
| --- | --- | --- | --- |
| 产品登记（管理员侧） | 把「厂商行＋型号引用」包装成带展示信息与单价的产品 | 复用 `/v1/admin/model-providers` 的厂商清单做候选，产品接口只管展示与价格字段 | `ModelProvider` 行必须存在且启用 |
| 发布关系 | 决定产品对谁可见 | 管理员勾选「全体租户」或指定租户 | 产品行 |
| 订阅与审批 | 建立「这个租户可以用这个产品」的关系 | 租户侧提交申请，管理员侧通过／驳回 | 发布关系（未发布不可申请） |
| 配额策略 | 给出按周期的用量上限 | 管理员按租户×产品设；未设＝不限 | 订阅关系（无订阅不设配额） |
| 用量事件 | 记下每次调用实际用了多少 | 由执行层在既有汇总段追加一行 | 任务上下文与厂商响应 |
| 拦截闸门 | 在入队处判定「有无订阅＋是否超限」 | 与并发上限同层，超限即拒 | 订阅、配额、用量事件 |
| 广场入口 | 只读目录与租户自助申请、自查看用量 | 独立构建产物＋独立入口 HTML | 上述接口 |

### 4.2 数据模型（五张新表，不动既有表的任何列）

- `model_products`：`id`、`provider_id`（外键指向 `model_providers.id`，删除策略 **RESTRICT**——被产品引用的厂商行走既有 409 守卫（响应状态码 409＝冲突，此处含义是「该厂商仍被引用，删除被拒」）的次序拦下，不静默级联）、`model_ref`（命名空间型号引用单串）、`display_name`、`summary`、`category`、`context_window`、`input_unit_price`、`output_unit_price`、`currency`、`price_unit`（价格按多少词元计，如每百万词元）、`enabled`（产品自身上／下架）、时间戳两列。
  - 单价列允许为空，空值语义＝「未定价」；页面与接口按空值直出该标签，不折算成 0。
  - 表内**不存** `base_url`、协议、密钥任何一项，全部经 `provider_id` 取，避免第二份厂商配置。
- `product_publications`：`product_id`、`audience`（取值 `all_tenants`／`tenant`）、`tenant_id`（`audience=tenant` 时必填）、`created_at`；约束＝同产品同租户唯一。
- `marketplace_subscriptions`：`tenant_id`、`product_id`、`status`（`pending`／`approved`／`rejected`／`expired`）、`requested_reason`、`decided_by`、`decided_at`、`created_at`；约束＝同租户同产品唯一，重复申请走「已存在即回报当前状态」，不产生第二行。
- `quota_policies`：`tenant_id`、`product_id`、`period`（`day`／`month`）、`max_requests`、`max_total_tokens`、`max_cost_minor_units`（金额以最小货币单位的整数存，避免小数误差）、三列均允许空＝该维度不限、`created_at`、`updated_at`；约束＝同租户同产品同周期唯一。
- `usage_events`：`id`、`task_id`（可空，供日后关联直通链路）、`tenant_id`、`product_id`、`provider_name`、`model_ref`、`input_tokens`、`output_tokens`、`total_tokens`、`vendor_reported_usage`（布尔，标记厂商是否回报了用量）、`cost_minor_units`（可空）、`latency_ms`、`attempt_count`（本次调用的降级尝试次数）、`created_at`；索引＝（`tenant_id`,`created_at`）与（`product_id`,`created_at`）；**只增不改不删**，写入失败只打审计事件与日志，不阻塞业务调用。

### 4.3 接口清单（方法与路径为设计口径，均未实现）

| 主体 | 接口 | 规则 |
| --- | --- | --- |
| 匿名 | `GET /v1/marketplace/catalog` | 只返回「已启用且已发布」的产品；字段白名单＝显示名／简介／分类／型号名／上下文长度／单价与币种／是否已定价；**不含**厂商 `base_url`、密钥状态、内部厂商名、租户与任务计数 |
| 租户 | `GET /v1/marketplace/subscriptions`、`POST /v1/marketplace/subscriptions` | 只能读写自己那一格；身份只由租户接口密钥确定 |
| 租户 | `GET /v1/marketplace/usage` | 只返回本租户当前周期与近 30 天聚合 |
| 管理员 | `/v1/admin/model-products`（清单／详情／新增／改／删）、`/v1/admin/model-products/{id}/publications` | 与厂商接口同一套管理员密钥校验，不改授权判定函数 |
| 管理员 | `GET /v1/admin/marketplace/subscriptions`、`POST /v1/admin/marketplace/subscriptions/{id}/decision` | 通过／驳回各写一条审计事件，带审批人标识 |
| 管理员 | `PUT /v1/admin/marketplace/quotas`、`GET /v1/admin/marketplace/usage-overview` | 配额写入与按产品／租户的用量汇总 |

新增接口一律挂在既有依赖之下：管理员侧用现成的管理员密钥依赖，租户侧用 `app/auth.py` 中的 `get_tenant`——即 12-19 已验证的「管理员密钥打租户接口 23 条全 403」那条闸口原样覆盖新接口，广场**不新增任何鉴权分支**。

### 4.4 身份、受众与可见性

- 凭据：复用租户接口密钥（Owner「裁-3」选 a）。不发虚拟密钥，不引入 `ConsumerCredential` 这类第二套凭据表。
- 入口：新建第三个独立入口 `/marketplace/`（Owner「裁-1」选 b，即新入口而非并入租户页），沿用 12-19 拆分已确立的做法——独立入口页（HTML，网页结构文件）、独立构建产物、共用组件库与共用底层，跨入口不互读凭据，产物隔离按出现次数取证。
- 受众边界：公网发布仍未授权，故该入口只经现有 `deploy/nginx-web.conf` 在本机／内网暴露，不新增端口发布、不进域名解析（DNS）与证书加密（TLS）配置。
- 已知安全取舍（登记不回避）：匿名可读目录意味着型号清单与单价对本机网络内任何人可见。若 Owner 日后要求收紧，改动面＝把目录接口挂上 `get_tenant`，一处即闭，无数据迁移。
- 对既有行为的零改动承诺：Agent 上现有的模型字段与执行链语义不变；广场的订阅与配额**只约束命中「已启用＋已发布」产品的调用**，未上架的型号引用不受广场判定（保持现状），以免改动既有任务路径。

### 4.5 计量与配额口径

- 词元数一律取厂商响应里的用量字段原值，缺失时记 0 并把 `vendor_reported_usage` 置否、页面显示「厂商未回报」，不做估算。
- 金额＝（输入词元数×输入单价＋输出词元数×输出单价）按 `price_unit` 折算，任一单价为空则金额为空并显示「未定价」；单价来源只有 `model_products` 一张表。
- 周期窗口按自然日／自然月，时区取主机时区；超限判定用「窗口内 `usage_events` 聚合值＋本次预估」与上限比较，超限返回 429（响应状态码，含义是「超出限额、暂时拒绝」）并在文案里点名是哪张表的哪个上限、当前读数与窗口。
- 历史不回填：既有 `tasks` 行（取证时 17 行）的用量不进 `usage_events`。
- OpenCode 直通链路能否带回用量＝**未验证**，本主题的用量覆盖范围先限平台异步任务与流式两条路径。

### 4.6 观测

- 管理员侧用量看板：按产品与租户两维度出调用数、总词元、金额（已定价部分）、平均与分位耗时、降级尝试次数；数据源只有 `usage_events` 一张表，聚合口径在接口内一处实现。
- `app/main.py` 中的 `metrics` 端点补词元与成本两枚计数器（按厂商与产品带标签），沿用现有管理员可见的暴露方式，不新开端口。
- 不引入外部日志服务与新的时序库。

## 5 假设与默认值（Owner 未逐条点名即按此执行）

| 号 | 假设（后面是大白话） | 若不成立的影响 |
| --- | --- | --- |
| A-1 | 可见性开关只有两把：产品启用＋已发布，两把都过才出现在目录里 | 若只要一把，需删 `enabled` 或删发布表其中一列 |
| A-2 | 「未定价」与「0 元」是两件事，绝不合并显示 | 若合并，成本看板会凭空造出免费项 |
| A-3 | 词元数不做估算补齐，厂商不回报就记未回报 | 若要估算，需另定算式并单独验收 |
| A-4 | 配额周期默认自然日，界面暂给日／月两档 | 加周期类型只扩枚举，不改表 |
| A-5 | 未设配额＝该维度不限，不当成 0 | 若默认拒绝，需另立一条全局开关并单独验收 |
| A-6 | 审批默认人工，`pending` 之外不引入第三种生效态 | 自动审批属于新需求，不在本主题 |
| A-7 | 用量事件写失败只登记日志，不拦业务调用 | 若要强一致，写入点与事务边界需重设 |
| A-8 | 广场页面复用现有组件库与共用底层，不引入新的界面框架 | 引框架属于另一个主题 |
| A-9 | 不接入第三方账号登录（OIDC，用外部账号登录的协议），也不做企业目录接入 | HiMarket 对应能力当日仍有未结缺陷 |
| A-10 | 用量不回填历史任务，广场自 M1 起算 | 回填需要单独的数据订正批次 |
| A-11 | 单价变动不回溯改写已发生的用量事件（事件按落库时口径冻结） | 若要重算历史，需另建快照口径 |
| A-12 | 广场判定只覆盖命中已发布产品的调用，其余保持现状 | 若要全域强制，属既有任务路径的行为变更，需另裁 |
| A-13 | 窄屏样式沿用既定「独立登记、暂不修改」，本主题不顺手改 | 与本文件无关，另次点名再动 |

## 6 实施批次、验收与回滚

M0（设计文档）已完成；M1 起每批都要 Owner 单独点名授权，本文件不自行放行任何批次。

| 批 | 内容 | 该批需要的新授权 | 通过判据（四态） | 反证要求（尺子必须能判红） | 回滚 |
| --- | --- | --- | --- | --- | --- |
| M1 | 建 `usage_events`＋在执行层既有汇总段追加写入 | 数据库迁移（先只在本机隔离库）、测试编写与执行 | 隔离库跑一次调用落 1 行且字段齐＝通过；生产库读数＝尚未执行（本批不申请） | 拔掉写入点后同请求落 0 行；断言若恒绿即作废重做 | 迁移回退删表＋该段代码撤出工作树 |
| M2 | 建 `model_products`／`product_publications`＋目录与匿名清单接口＋广场只读页 | 同上（迁移需点名） | 未发布产品在两个接口各 0 条、已发布全出；产物命名与拆分基线可比 | 关掉发布开关后目录读数回 0；漏关即判红 | 两张表回退＋页面路由摘除 |
| M3 | 申请与审批闭环 | 同上 | 通过／驳回／重复申请三条路径读数齐；管理员密钥打租户接口仍全 403（无权限）不回归 | 用改动前镜像跑同请求应出现越权读数，作为红对照 | 表回退＋接口注销 |
| M4 | 建 `quota_policies`＋入队处拦截 | 同上 | 超限返回点名上限与当前读数的 429，未超限不受影响 | 上限调 0 必须全拦、调回必须全通；两档同值＝尺恒真，判红 | 清空策略表即恒放行 |
| M5 | 用量看板＋`metrics` 端点补计数器 | 现役容器装载（另次点名） | 看板每格与 `usage_events` 聚合逐格对得上；金额列对已定价与未定价两种产品分别出数 | 造一行已知用量验算式，期望值手写在用例里、不调用被测同源函数 | 前端区与计数器回退 |
| M6 | 现役装载与端到端复测 | 镜像重建（固定口径：项目名 `hermes-oc`＋两份 compose 文件同带＋仓外环境文件＋清华镜像构建参数）＋真实库迁移 | 容器内代码与宿主同值；目录／审批／拦截各 1 次真机读数 | 装载前后逐文件哈希对比；无差异不得称已装载 | 按台账记录的上一批镜像 ID 回切 |

**真实业务计量验收的前置（Owner「裁-5」选 b，即先等厂商密钥接线）**：金额与词元的**真实读数**验收必须等真实厂商密钥接线完成后进行。因此 M1 与 M5 的验收上限写死为两格——「写入路径与算式在替身数据上成立」可以判通过，「真实业务用量口径准确」在本主题内一律记 **BLOCKED（前置＝厂商密钥接线，责任方 Owner）**，不得被替身数据顶替成通过。

## 7 权限与资源状态台账（用沟通规范的六个状态词，与 §6 的四态分表不互推）

| 需要的授权 | 状态 | 责任方 |
| --- | --- | --- |
| 新建并写入本文件（M0） | PASS（Owner 本轮点名） | Me |
| 数据库建表与迁移执行 | PASS（M2 落地轮 12-19 11:0x 点名：生产库 `hermes` 已升到 `20261219_014`，`usage_events`／`model_products`／`product_publications` 三表已建；本机隔离库 `probe_m1`／`probe_m2` 建完即删）＋M3 轮按 §6 的 M3 行只跑隔离库：迁移 `20261219_015` 在一次性库 `probe_m3` 上 27 门判据全过、库已删（现 `pg_database` 内 0 枚）；生产库本轮复测＝head `20261219_014` 且新表 0 张，升 015 属 §6 的 M6 行＝待点名；M4 轮同口径只跑隔离库＝迁移 `20261219_016` 在一次性库 `probe_m4`／`probe_m4b` 上 19 门判据 0 红、两库建完即删（收尾复测 `pg_database` 内 0 枚），生产库本轮首尾同一读数（head `20261219_014`、public 内 11 张表、`quota_policies` 表 0 张）；升 015＋016 属 §6 的 M6 行＝待点名（见 §17.2）；闭口轮 12-19 14:2x 业主 Close 表点名＝生产库已升 `20261219_015`＋`20261219_016`，现 head `20261219_016`／13 张表，声明与实存逐项对账＋7 条约束真打＋尺子可判红，见 §18.2 | Owner |
| 新增容器／端口发布／反向代理改动 | NOT AUTHORIZED（M2 落地轮未新增：只重建 api／worker／migrate 并替换 `web/dist` 内容，`deploy/nginx-web.conf` 未改） | Owner |
| 外网拉取镜像 | NOT AUTHORIZED | Owner |
| 磁盘回收与旧镜像清理 | NOT AUTHORIZED（旧档清理归 Owner） | Owner |
| 测试代码编写与测试执行 | PASS（M2 落地轮点名：新增 `tests/test_marketplace_catalog.py` 11 个用例，全套 222 过／3 跳／退出码 0）＋M3 轮点名（「按 M2 同样的批次口径落地」）：新增 `tests/test_marketplace_subscriptions.py` 9 个用例（`pytest --collect-only`＝`9 tests collected in 0.35s`），全套 `231 过／3 跳／0 红`、退出码 0（12-19 12:01 实跑，`/tmp/m3_full_suite.txt`）＋M4 轮点名（指令「继续开 M4，按 M2／M3 同样的批次口径落地」）：新增 `tests/test_marketplace_quotas.py` 19 个用例（`--collect-only`＝`19 tests collected`），单文件 `19 过／0 红`、全套 `250 过／3 跳／0 红` 且退出码 0（12-19 13:14 实跑，`/tmp/m4_retarget.txt`／`/tmp/m4_fullsuite_final.txt`）；闭口轮点名后再跑一次＝`254 过／3 跳／0 红`、25.42 秒、退出码 0（14:4x 提交前实跑，`/tmp/m4-close/pytest_commit_pre.txt`，较 13:14 多出的 4 个节点是闭口轮补的用例） | Owner |
| 现役容器重建装载 | PASS（M2 落地轮点名：三份编排件同带重建，api `4f105cd2eb18`／worker `022c070a2cbe`，容器内代码与宿主逐文件同值）＋M3／M4 两轮各 0 次重建；13:15 复测＝现役 api 容器 `d38f389d9951` 内 8 份代码文件的 md5 与宿主逐份不等，容器迁移目录内 015／016 两份缺席（见 §17.6）；闭口轮点名＝14:24:46 合并重建 api `24dae99b9786`／worker `129f86968566`，两容器内 `app/` 顶层 21 份代码文件的校验摘要集合与宿主逐枚同值、迁移目录含 014／015／016、两容器闸门开关读到 `true`，见 §18.3 | Owner |
| 生产库业务数据写入（登记型号产品与发布） | PASS（M2 闭口轮 12-19 11:2x 点名「完成 M2 剩下内容」：`model_products` 1 行＋`product_publications` 1 行 all_tenants；两枚探针租户建后即删；单价与上下文窗口未代填） | Owner |
| 真实厂商请求 | PASS（M2 落地轮点名：AMD 免费线异步全链路 2 次最小流量，替身租户与 Agent 已删）＋M3／M4 两轮各 0 次（本批判据全部走替身数据）；闭口轮点名＝AMD 线最小流量本轮成功落账 9 次（以库内新增账行数为准，9/9 为厂商上报用量），另 5 次打在无密钥的坏厂商上以失败终态返回、不落账，见 §18.6／§18.7 | Owner |
| 公网发布／域名解析（DNS）／证书加密（TLS） | NOT AUTHORIZED | Owner |
| 版本库写入（含提交本文件） | PASS（只限 M2 落地轮点名的那一次：提交 `85ce44b`／38 个文件；远端推送未点名＝0 次；本文件仍被 `.gitignore` 的 `docs/*` 挡住未入库）＋M3 轮＝NOT EXECUTED（版本库写入 0 次，本轮 7 份改动全在工作树）＋M4 轮＝NOT EXECUTED（版本库写入 0 次，本轮 10 份改动全在工作树；HEAD 仍是 M2 那次提交 `85ce44b`）；闭口轮点名一次＝提交 `0046f4c`／14 份文件／2417 增 24 删，14 份路径的工作树差异 0 行；并行线的 7 份改动与本文件、本机替身库均未并入；远端推送未点名＝0 次，见 §18.8 | Owner |

## 8 风险与外部依赖

- **重复权威风险**：把目录或路由搬进任何外部系统都会造成同一职责两处规则，与本主题设计原则相抵；本文件以「目录只有 `ModelProvider` 一个源、判定只有入队处一处闸门」为约束。
- **计量可信度风险**：真实厂商用量当日只有 1 次样本（AMD 免费线经异步全链路那一次），且 OpenCode 直通链路是否回报用量未验证；相关判据已按 §6 的 BLOCKED 条款冻结，不得用替身数据冲抵。
- **磁盘与内存风险**：根分区已用 95%、可用内存 7.37 GiB，本主题任何新增大体积依赖需 Owner 先腾盘；执行者不自行清理镜像与他人备份。
- **文档跟踪风险**：本文件当前落在 `.gitignore` 中 `docs/*` 那行的忽略范围内（该文件只反向放行了 `docs/phase-b-plan.md`）。若要入库，需 Owner 在 `.gitignore` 追加一行白名单并自行提交——执行者不改该文件、不执行版本库写入。
- **共写档风险**：`docs/phase-b-plan.md` 与 `docs/opencode-integration-checklist.md` 由两个执行者并发写；本主题正文一律住本文件，向那两份只留指针，不搬读数。

## 9 单元状态台账（三态分开写：代码就绪／未启用／已可达并验证）

| 单元 | 代码就绪 | 未启用 | 已可达并验证 |
| --- | --- | --- | --- |
| 用量台账表 `usage_events` 与执行层写入段（M1） | 是（已进版本库 `85ce44b`） | 否（生产库已建表、现役容器已装载） | 部分是（真机落 1 行：`tokens=31/50/81`／`reported=true`／`latency_ms=9213`；`cost_minor_units` 与 `product_id` 仍空，真实用量口径按 §6 记 PENDING）；15:1x 处置轮在工作树为该表加了一枚可空列 `charged_product_id`（迁移 `20261219_017`，未升生产库、未装载，见 §19.2） |
| 目录两张表、两份清单接口、`/marketplace/` 只读入口（M2） | 是（已进版本库 `85ce44b`：`app/marketplace.py`、`app/routes/marketplace.py`、迁移 `20261219_014`、`tests/test_marketplace_catalog.py`、`web/marketplace`＋`web/src/marketplace`） | 否（生产库已迁移并登记 1 条产品、现役已装载，`/v1/marketplace/*` 在 18801 可达） | 是（12-19 11:2x 真机四态读数齐：未发布两接口各 0、只发布某租户时匿名 0／该租户 1／对照租户 0、发布全体后三处各 1、关产品闸回 0 开回 1；匿名出参键集合＝白名单 11 键且禁用名 0 命中；现役发布件三入口密钥 0 交集；见 §15） |
| 订阅申请与审批（M3） | 部分是（工作树已落 7 份＝`app/models.py` 的 `MarketplaceSubscription`、迁移 `20261219_015`、`app/marketplace.py` 的闸门与申请／裁决段、`app/routes/marketplace.py` 的四条接口、`app/schemas.py` 三份出入参、`app/main.py` 一枚路由注册、`tests/test_marketplace_subscriptions.py`；0 份进版本库） | 部分是（生产库未升 015、现役镜像未装载＝现侧未启用；隔离库 `probe_m3` 与替身库两侧均可达） | 部分是（替身侧三条路径读数齐＝通过／驳回／驳回后重申请各 1 次，`231 过／3 跳／0 红`＋变异反证 23/26 红；现役真机申请→审批读数按 §6 属 M6＝0 次；页面侧无入口，见 §16.7；详见 §16）；闭口轮现值＝015 已进生产库、现役已装载、真机「自申请→管理员批准→放行」一条读数齐（§18.4），三态改判见 §18.11 |
| 配额策略与入队拦截（M4） | 部分是（工作树已落 10 份＝`app/models.py` 的 `QuotaPolicy`、迁移 `20261219_016`、`app/marketplace.py` 的配额与判定层、`app/routes/marketplace.py` 的三面、`app/routes/tasks.py` 的三处入队闸门、`app/schemas.py` 两份出入参、`app/config.py`＋`.env.example` 的单一开关、`app/usage.py` 的产品归属段、`tests/test_marketplace_quotas.py`；0 份进版本库） | 部分是（生产库未升 015／016、现役镜像未装载＝现侧未启用；隔离库与替身库两侧均可达） | 部分是（替身侧 19 个节点读数齐＝429 点名上限与当前读数、上限调 0 全拦、删行全通、无策略行恒放行、自然日／自然月边界、未定价不误触成本窗；变异反证 15 例全打红＋1 例恒绿对照；全套 `250 过／3 跳／0 红`；现役真机 0 次读数，见 §17）；闭口轮现值＝已进版本库 `0046f4c`、生产库已升 016、现役已装载且开关为真，三态改判见 §18.11；真机读数已落＝未订阅 403／放行 202→succeeded／上限调 0 全拦／删行全通／6 发并发不超发／单价冻结／失败不扣额／降级只记一行（§18.4～§18.7）；15:1x 处置轮把降级流量的扣额归属从应答厂商产品改到入队时判定的请求产品（成本仍按应答厂商单价），隔离库 9 条判据全过＋两组变异各红 4／5 条，生产升库与现役装载待点名，见 §19 |
| 用量看板与 `metrics` 计数器（M5） | 否（未开工） | 不适用 | 不适用 |
| 被复用的既有能力（厂商目录／路由／降级／双协议／租户密钥校验／用量累加段） | 是（现役已装载，12-19 台账记录） | 否 | 部分是（AMD 线真实调用累计 3 次：12-19 11:0x 两次＋11:2x 上架后 1 次，`Messages` 协议线与降级线各 0 次，见 §15.3／§15.6）；闭口轮更新＝AMD 线成功落账累计 12 次（本轮 9 次），降级线在真机已跑通 1 条成功腿（两次尝试记一行账，§18.7），`Messages` 协议线（厂商的第二种对话接口协议）走配额闸门的读数仍 0 次 |

## 10 遗留事项归档（四类）

- **暂不实施**：外部模型网关与外部门户栈（Owner「裁-2」选 a＝不引入）；虚拟接口密钥签发（Owner「裁-3」选 a＝复用租户密钥）；把两个入口重新合并为带角色菜单的单页（12-19 已否，不再重议）；广场页面侧的「申请」按钮与管理员审批界面——§6 六个批次行无一声明拥有这块前端（M3 行只写接口，M5 行只写用量看板前端区），12-19 M3 轮不擅自建，归属批待裁（见 §16.7）；配额管理区与租户侧「我的用量」展示同样无批次行认领——§6 的 M4 行只写建表与入队拦截，M4 轮不擅自建前端（见 §17.7）。
- **独立问题**：本文件是否加入 `.gitignore` 白名单并入版本库（Owner 侧动作）；开发端口页面残留的三枚旧浏览器本地存储键（另次点名清理，与本主题无关）；12-18 遗留的两层服务商标识值改名与文档措辞统一（沿用既定「暂缓／另次点名」，本文件不重开）；`alembic check` 现存的 6 条既存漂移读数（`memory_entries` 两枚索引、`tenants.status` 可空性、`tenants.api_key` 唯一约束与索引对）——不涉 M3 新表，另次处理（读数见 §16.2），12-19 M4 轮在 head `20261219_016` 复测仍是同样 6 条且 `quota_policies` 0 命中（见 §17.2）；§4.3 第 116 行 `GET /v1/marketplace/usage` 与第 119 行 `GET /v1/admin/marketplace/usage-overview` 两格在 §6 无批次行认领，M4 未建、归属待裁；`quota_policies` 只有（租户，产品，周期）粒度，租户级或全局默认上限无设计，若要须另批改表。降级候选的选取不看订阅表，所以「未订阅产品可经降级被触达」这一格业主 15:1x 的裁定没覆盖，已按独立问题留在 §19.6（同轮已修的是扣额归属）。
- **后续阶段事项**：真实厂商密钥接线后补 M1／M5 的真实用量验收（前置为「裁-5」选 b）；广场上线后把租户工作台与管理员侧读数换成现役真库读数；多模型对比场这类门户玩法若要，另立主题重议；M3 收尾后的四项后续＝生产库升 `20261219_015`、现役 api／worker 合并重建装载、现役真机的申请→通过与申请→驳回两条读数、一次版本库提交——业主 12-19 12:2x 表态「我不做任何操作」＝本批不执行，解除条件为另行点名（见 §16.9）；M4 收尾后的四项后续＝生产库升 `20261219_015`＋`20261219_016`、现役 api／worker 合并重建装载、现役真机的「上限调 0 全拦→删行全通」两条读数、一次版本库提交——同属 §6 的 M6 行，本批 0 次（见 §17.7／§17.9）。闭口轮 12-19 14:0x 业主 Close 表点名后，上面两组「四项后续」里的生产升库、合并重建装载、现役真机读数、版本库提交已逐项执行完毕（§18.1～§18.8），这两条不再作为待办；仍留在后续阶段的是 M5 看板与 §4.3 两格用量接口的批次认领。15:1x 处置轮另留三项待点名＝生产库升 `20261219_017`、api／worker 合并重建装载、仓内测试的编写与执行（规则要求逐次授权），清单与前置见 §19.7。
- **尚未验证**：OpenCode 直通链路是否回报用量；分位耗时所需数据量是否足够；未定价产品在看板上的聚合表现；HiMarket 全套镜像的实际磁盘占用（拉取未获授权，本轮 0 次）；订阅三态在现役真机的实际读数，以及「通过／驳回」对调用行为的实际影响——M4 的配额与入队拦截尚未接线，本批只在替身库与隔离库验证（见 §16.7）；`quota_policies` 与入队闸门在现役真机的实际读数＝0 次；降级换厂商后落账归属仍按应答厂商反查，该形状在真机的低读幅度未验证（本轮替身侧只有「忽略了 N 行无金额」文案格）；`MARKETPLACE_GATE_ENABLED` 无编排件透传，装载批次需在环境文件里显式点名才改得动。闭口轮后该键已由 `docker-compose.yml:86`／`:144` 透传（默认仍关）且现役两容器读到开，此格从「尚未验证」移出；仍未验证＝置假后的现役放行对照（本批未在生产关闸试验）、`Messages` 协议线的配额路径、按能力拒绝的形状、成本与 Token两种窗口的真机读数（本轮只测请求数窗口）、同步模式入口的真机闸门读数（本轮 19 次提交全为异步）。15:1x 处置轮新增两格未验证＝`TZ` 生效后既有账行在新窗口切界下的重划幅度（只证了边界挪 8 小时，没量过一批真账的读数差）、现役侧的扣额归属读数（现役仍是改动前镜像）。

## 11 M0 本轮执行记录

写入面＝本文件一份（新建，未改任何既有文件）。未执行清单＝代码 0 行、数据库迁移 0 次、容器 0 个、端口 0 处、测试编写 0 行、测试执行 0 次、外网拉取 0 次、真实厂商请求 0 次、版本库写入 0 次、公网发布 0 处；HiMarket 镜像体积未测。证据口径＝§2 全部读数为只读命令与只读库查询所得，采集时刻见该节标题；对外部仓库的核验为当日抓取，引用其提交号 `19fd752` 与发布版本 v0.8.3，属时点值。

## 12 M1 本轮执行记录（用量台账建表＋写入段）

Owner 点名范围＝建 `usage_events`、在既有汇总段接写入、迁移只跑本机隔离库、测试编写与 pytest 一并点名。以下读数全部为本轮实测。

**写入面（工作树 5 个文件，全部未提交）**

| 文件 | 动作 | 内容 |
| --- | --- | --- |
| `app/models.py` | 改 | 新增 `UsageEvent` 映射类（放在 `TaskStatus` 之前），补 `Boolean` 导入，表尾两条 `Index(...)` |
| `app/usage.py` | 新建 | `normalize_usage`／`answering_provider`／`attempted_vendor_calls`／`_insert_event`／`record_usage_event` |
| `app/execution.py` | 改 | 成功段在 `task.completed_at = utcnow()` 之后调 `record_usage_event`，只读已有汇总量，不改结果载荷 |
| `migrations/versions/20261219_013_usage_events.py` | 新建 | 单链头 `20261218_012 → 20261219_013`，14 列＋4 条二级索引＋两条外键，`downgrade` 逐条回退 |
| `tests/test_usage_events.py` | 新建 | 5 个用例（写入落 1 行／缺读数记 0 且可见／写失败不拖垮任务／应答厂商与计费次数取自台账／厂商报文形状映射不估算） |

**隔离库验证（18 项判据全过，库名 `probe_m1`，跑完 `DROP DATABASE`，实例回到 4 库）**

1. 空库起跑：`alembic upgrade head`（`alembic` 是数据库表结构版本迁移工具，本仓的建表链住在 `migrations/`）退出码 0，`alembic_version` 落在 `20261219_013`。
2. 表形状：14 列列名与顺序与迁移一致；可空列只有 `task_id`／`product_id`／`cost_minor_units`；词元与耗时列为 integer、`vendor_reported_usage` 为 boolean、字符串列为 character varying；列级默认 `0` 与 `false` 到位。
3. 索引与外键：`pk_usage_events`＋`ix_usage_events_task_id`＋`ix_usage_events_product_id`＋`ix_usage_events_tenant_created`＋`ix_usage_events_product_created` 五条齐全；`tenant_id` 外键 `confdeltype=c`（CASCADE）、`task_id` 外键 `confdeltype=n`（SET NULL）。
4. 迁移与模型对账：`alembic check` 的输出中 0 处提到 `usage_events`（该表无漂移）。同一条输出里另有 6 个仓库既有的漂移操作，类型为 `add_index`／`remove_constraint`／`remove_index`／`modify_nullable`，落点在 `tenants.api_key` 的唯一约束与索引形状以及若干列的可空性——属 M1 之外的既存事实，本轮只登记不修改。
5. 真表写入：经 `record_usage_event` 走原生 PostgreSQL 插入 1 行，读数 `tokens=(11,22,33)`／`provider_name=amd`／`attempt_count=1`／`latency_ms=777`／`vendor_reported_usage=true`／`created_at` 非空／`cost_minor_units` 为空。
6. 存档点语义：在同一会话内先制造主键冲突（嵌套 `begin_nested` 内两次同主键插入），冲突回滚后会话仍可用且外层更新提交成功，事件行数 `1→1`；再以表级 `CHECK` 约束违反验 `record_usage_event` 返回 `False` 且任务行照常提交。这两格证明「写台账失败不拖垮任务」在 PostgreSQL 上成立，而不只在 SQLite（一个单文件嵌入式数据库引擎，本仓测试库用它）上成立。
7. 回退与重放：`downgrade 20261218_012` 后表消失；再次 `upgrade head` 后 14 列恢复且头值为 `20261219_013`。
8. 生产库未被触碰：`hermes` 库中 `usage_events` 不存在（`information_schema` 计数 0），`alembic_version` 仍为 `20261218_012`。

**测试与反证**

- 目标文件：`tests/test_usage_events.py` 5 过／0 红（0.60 秒）。
- 全套：`pytest tests -q`（`pytest` 是本仓使用的 Python 测试运行器，负责发现并执行 `tests/` 下的用例） → 211 过／3 跳／退出码 0（19.31 秒）。3 次跳过全部来自 `tests/test_phase_b_e2e.py` 的真实厂商闸门，本轮未触碰。
- 变异反证（改前基线副本先跑出绿，再逐份复制工作树施加变异，原始树零改动，`/tmp/redctl_m1` 用后即删）：5 个变异全部判红且红在预期用例上——拔掉执行层写入点使两条落库用例红；强制 `vendor_reported_usage=True` 使「缺读数仍可见」与形状映射两条红；把写失败兜底的 `except Exception` 换成不可能的异常使「写失败不拖垮任务」那条红；让应答厂商不再读尝试台账使归属用例与落库用例同时红；把总词元改成入参相加使不估算那条红。

**本轮未执行**

真实厂商请求 0 次；生产库迁移 0 次；现役容器重建与装载 0 次；版本库写入 0 次；`README.md`／`.env.example`／阶段B 方案件／共写台账均未改动（本批不涉它们，台账回写待 Owner 点名）。

**顺序风险登记（不阻塞本批交付）**

代码先落工作树、迁移后跑生产库之间，线上每一次模型调用都会命中写台账失败并记一条 `usage_event_write_failed` 审计（表不存在）。因此 M6 的现役装载必须与生产库迁移同批或后置，判据＝装载前 `usage_events` 已存在且 `alembic_version` 为 `20261219_013`。另一处既存事实：本仓库 `app/models.py` 只声明外键未声明 `relationship()`，SQLite 默认不校验外键，故 `tests/` 里插入顺序不暴露问题；PostgreSQL 会校验——隔离库首轮即因 `tasks.agent_id` 缺父行而失败，已按父行先插修正探针，产品代码未因此改动。


## 13 M2 本轮执行记录（型号产品两张表＋两份清单接口＋广场只读页）

采集时刻 12-19 10:32～10:50。Owner 点名范围＝建表与迁移只跑本机隔离库、两份清单接口、只读页面、测试编写与测试执行。以下每条读数都来自本轮实际跑过的命令；未执行项集中在 §13.7，不与已执行项混写。

### 13.1 写入面（全部只落工作树，版本库写入 0 次）

| 文件 | 动作 | 内容 |
| --- | --- | --- |
| `app/models.py` | 改 | 新增 `ModelProduct`／`ProductPublication` 两个映射类。`priced`（是否已定价）是映射类上的只读属性＝两个方向单价任一非空即为真，不落数据库列，免得同一事实存两处 |
| `app/marketplace.py` | 新建 95 行 | 可见性判定与两份出参的唯一实现处：`visible_products()`（`:47`）／`catalog_entry()`（`:73`）／`offering_entry()`（`:91`）／`bare_model_name()`（`:41`），加匿名字段白名单 `ANONYMOUS_FIELDS`（`:16`，11 个键）与禁用字段名清单 `FORBIDDEN_LABELS`（`:30`，7 个名字） |
| `app/routes/marketplace.py` | 新建 277 行 | 管理侧 7 条（产品列表／登记／详情／改／删／读发布／替换发布）＋公开 2 条（`GET /v1/marketplace/catalog` 匿名、`GET /v1/marketplace/offerings` 需租户密钥）。两条公开路由的可见性说明句各一条（`:38`／`:39`） |
| `app/schemas.py` | 改 | 6 个模型：`PublicationTarget`（`:185`）／`PublicationOut`（`:198`）／`ModelProductCreate`（`:204`）／`ModelProductUpdate`（`:223`）／`ModelProductOut`（`:240`）／`ProductPublicationsReplace`（`:260`） |
| `app/main.py` | 改 | 两个路由前缀注册（`:85`／`:86`） |
| `app/routes/providers.py` | 改 | 删厂商行的既有 409（409＝请求与现状冲突，此处指「该厂商仍被产品引用」）守卫链上补一道：`app/routes/providers.py:227` 先数产品行数，非 0 即拒并写明条数，使数据库外键的 RESTRICT（被引用即拒删）不以 500 形态冒到调用方 |
| `migrations/versions/20261219_014_marketplace_catalog.py` | 新建 103 行 | 迁移号 `20261219_014`，单链头 `20261219_013 → 20261219_014`，一个号内建两张表：`model_products` 14 列＋唯一约束 `(provider_id, model_ref)`＋2 条索引；`product_publications` 5 列＋受众形状检查约束＋4 条索引（含 2 条部分唯一）；`downgrade`（`:95`）按逆序逐条回退 |
| `tests/test_marketplace_catalog.py` | 新建 387 行 | 11 个用例，逐格见 §13.4 |
| `web/marketplace/index.html`＋`web/marketplace/main.jsx`＋`web/src/marketplace/Marketplace.jsx`（140 行）＋`web/src/shared/api/marketplace.js`（8 行） | 新建 | 第三个入口的只读页。前端只调匿名目录接口，页面里没有密钥输入框、不读浏览器本地存储 |
| `web/vite.config.js` | 改（该件本身未进版本库） | 构建入口从 3 个增到 4 个（新增 `marketplace: "marketplace/index.html"`），拆分注释同步为四入口口径 |
| `web/index.html` | 改 | 补一张「模型广场」入口卡片（`:61`），并把开头「管理员后台与租户工作台是两个独立页面」那句改成三入口口径（`:48`） |

更正一条：本轮会话早期把迁移记作 `20261219_014`＋`20261219_015` 两枚。盘上复测＝`migrations/versions/` 目录里只有 013／014 两枚新文件，014 一个号建两张表，015 不存在。以本表为准。

### 13.2 隔离库对账（库名 `probe_m2`，建在现役 Postgres 实例内，收口时 `DROP DATABASE`，实例回到 4 库）

33 项判据全过、0 项失败（脚本 `/tmp/m2_pg_probe.py`，日志 `/tmp/m2_pg_probe_out3.txt`，采集 10:35～10:36）。要点：

1. 起点与链条：`probe_m2` 建库后 public 模式 0 张表；`alembic upgrade head`（`alembic`＝数据库表结构版本迁移工具，本仓的建表链住在 `migrations/`）退出码 0；`alembic_version` 读到 `version_num='20261219_014'`。
2. `model_products` 形状：14 列的列名与顺序与迁移件一致（集合差为空）；可空列只有 `context_window`／`input_unit_price`／`output_unit_price` 三列；列默认读到 `'USD'::character varying`／`1000000`／`true`／`CURRENT_TIMESTAMP`。不送任何价格列插一行，回读为 `enabled=t`／`currency=USD`／`price_unit=1000000`／两向单价为空——默认值由数据库兜住。
3. `product_publications` 形状：5 列，可空只有 `tenant_id`。
4. 外键（从系统表 `pg_constraint` 直读删除规则字母）：`model_products.provider_id → model_providers` 为 `r`（RESTRICT＝被引用即拒删）；`product_publications.product_id → model_products` 与 `product_publications.tenant_id → tenants` 均为 `c`（CASCADE＝随主行删）。
5. 索引：9 条（2 枚主键唯一索引＋`uq_model_products_provider_model`＋4 条普通二级索引＋2 条部分唯一）。两条部分唯一的实际定义读回为 `WHERE audience = 'all_tenants'` 与 `WHERE tenant_id IS NOT NULL`。
6. 行为对撞（写真数据撞真约束，逐条报出数据库原文）：同厂商同型号重复登记被拒（`Key (provider_id, model_ref)=(m2probe-a, m2probe-a/gpt-4o-mini) already exists`）；同型号换厂商可登记；`all_tenants` 带租户号被检查约束拒、`tenant` 缺租户号被拒（两条 `Failing row contains ...` 均在日志内）；同产品第二条 `all_tenants` 被拒、同产品同租户第二条被拒，而「同产品＋`all_tenants`＋另一租户各一条」共存通过；指向不存在租户号的发布被外键拒（`is not present in table "tenants"`）；删被产品引用的厂商被拒（`still referenced from table "model_products"`）；删产品后其发布行剩 0 条。
7. 漂移尺：`alembic check` 输出里提到这两张表的条目 0 条。该命令整体仍非 0（rc=255），非零项全在 `tenants` 表——`api_key` 的唯一约束与索引形状、`status` 的可空性等既存漂移，M1 轮已登记，本批不碰。因此这条判据只能读输出文本、不能只看退出码。
8. 回退与重放：`alembic downgrade -1` 退出码 0，两张表计数回 0；再次升到头，计数回 2。
9. 生产库未被触碰：库 `hermes` 的 `version_num` 仍是 `20261218_012`，`model_products`／`product_publications`／`usage_events` 三张表存在数 0，public 模式表总数 8。

### 13.3 对 §6 中 M2 那行三格判据的逐格结论

- 「未发布产品在两个接口各 0 条、已发布全出」＝PASS。替身数据上：登记但未发布的产品在匿名目录与租户清单各 0 条；把发布集合替换为含 `all_tenants` 后两接口同时出它；只发布给某租户的产品只在该租户清单出现且标 `published_to=tenant`，匿名目录与其他租户各 0 条；替换为空集后两接口回 0 条且库里发布行 0 条。
- 「关掉发布开关后目录读数回 0」＝PASS。用例 `test_catalog_requires_both_gates_and_reopening_them_restores_the_entry` 验两道闸（产品 `enabled`、厂商 `enabled`），每道关掉目录都不含该产品、改回立即恢复；§13.5 的 M1／M2 两组变异（各拔掉一道）也让同一条用例判红，说明这道判据不是恒绿。
- 「产物命名与拆分基线可比」＝PASS。10:50 复测构建产物：`web/dist/marketplace/index.html` 只引用 3 份文件（`marketplace-CdqYyLIt.js`／`shared-B5VC-hY1.js`／`styles-CZIMRViR.css`）；在这两份 JS 里检索 `admin_key`／`tenant_key`／`/v1/admin/`／`sessionStorage`／`localStorage`／`v1/agents` 各 0 命中；`admin_key` 只出现在 `admin-C5AAxSvF.js`、`tenant_key` 只出现在 `tenant-QIzEQyNO.js`。广场产物与两把密钥在产物层无交集。

### 13.4 仓内用例（`tests/test_marketplace_catalog.py`，11 个）

| 用例 | 断言的判据 |
| --- | --- |
| `test_admin_lifecycle_books_namespaced_ref_and_edits_price` | 登记即得命名空间串（`厂商/型号`）且出参另给裸型号名；改价、两枚清除开关、删后详情 404（404＝查无此物） |
| `test_product_registration_names_every_missing_precondition` | 厂商不存在／型号未在厂商声明／厂商已停用／展示名留空——四道各 422（422＝请求体不合规则）且错误文案各自点名是哪一道 |
| `test_second_product_for_the_same_vendor_and_model_is_refused` | 同厂商同型号重复登记 409，同型号换厂商可登记 |
| `test_catalog_requires_both_gates_and_reopening_them_restores_the_entry` | 两道闸门各关各回，目录读数随之 0／恢复 |
| `test_anonymous_payload_is_a_field_whitelist_without_vendor_internals` | 匿名出参键集合与 `ANONYMOUS_FIELDS` 完全相等；序列化正文里 `FORBIDDEN_LABELS` 各名 0 命中，厂商内部标识与厂商地址 0 命中 |
| `test_tenant_offerings_add_private_listings_and_keep_the_two_entry_split` | 租户清单多出「仅发布给该租户」的条目；别的租户与匿名各看不到；管理员密钥打这个租户接口 403（无权限）、不带密钥 401（未授权）——两入口拆分不回归 |
| `test_publication_writes_name_the_bad_input_and_empty_set_closes_the_listing` | 未知租户号／缺租户号／多余租户号／一次请求里重复目标各 422；清空集合后接口回空表 |
| `test_publication_uniqueness_is_enforced_per_audience` | 绕过接口直插第二条同受众行报 `IntegrityError`（完整性约束冲突）；不同租户可并存 |
| `test_vendor_delete_is_refused_while_a_product_references_it` | 厂商被产品引用时删除得 409 并写明条数；先删产品（发布行随之清空）再删厂商成功 |
| `test_unpriced_product_never_reads_back_as_free` | 两向都空时 `priced=false` 且单价为 `None`；把一侧填 0 后 `priced=true` 且值仍是 0——未定价与免费是两个读数 |
| `test_admin_products_endpoints_reject_missing_and_bad_keys` | 缺密钥 401、错密钥 401；不存在的产物在详情／替换发布／删／改四种方法上各 404 |

### 13.5 测试执行与反证

- 全套 `pytest tests -q` 在本轮跑两次，读数一致：**222 过／3 跳／退出码 0**（10:33 用时 40.31 秒，改完前端后 10:48 复跑 21.13 秒）。节点数较 M1 轮的 211 增 11，增量全部来自本批新文件。3 次跳过全部来自 `tests/test_phase_b_e2e.py` 的真实厂商闸门，本批未触碰。
- 目标文件首轮（10:32）为 **4 红／7 过**，红在 §13.4 第 4／5／6／7 行那四条；同一分钟内改后单跑为 **11 过／0 红**。首轮日志里可见租户创建返回 422，是租户分区那几条连带失败的可见线索；此处只登记两个读数与线索，不追因果。
- 变异反证（8 组，脚本 `/tmp/m2_redctl.py`，日志 `/tmp/m2_redctl_out.txt`）：每组在 `/tmp/redctl_m2` 下新建一份整树 rsync 副本、只改一处产品代码再跑同一测试件；两份副本目录已删（`ls` 复测报「没有那个文件或目录」），原始工作树未被探针写过——收口时复测 `app/marketplace.py:73-96` 里 `api_key`／`"provider_id"` 两个变异注入键 0 命中、白名单过滤行仍在。基线副本先测得绿（11 passed）以证明尺子非恒红。**7 组按预期判红，且各红在预期用例上**：拔掉厂商闸门、拔掉产品闸门、删掉租户受众放宽、把型号名改成命名空间串（两条同时红）、发布时不查租户存在、放行一次请求内的重复目标、撤掉厂商删除守卫。
- 第 8 组「把白名单过滤那行删掉」当时**恒绿**，如实登记：`catalog_entry()` 里构造的键本来就等于白名单，删掉过滤行不改变任何出参，所以那把尺当时不成立。改判方式＝用两档模拟将来多出一列（脚本 `/tmp/m2_redctl_m3.py`，日志 `/tmp/m2_redctl_m3_out.txt`，10:48 复跑）：① 出参多加 `provider_id`／`api_key` 两列但保留过滤 → 判绿（证明过滤能吃住这种漂移）；② 同样加列但删掉过滤 → 判红且红在 `test_anonymous_payload_is_a_field_whitelist_without_vendor_internals`。两档读数不同才算这条成立，同值即恒真；这里 ① 绿 ② 红，白名单用例判为有效尺。

### 13.6 页面读数（内置浏览器，一次性环境）

为验证页面本轮另起了一次性后端（端口 8021，指向 `/tmp/m2_probe.db` 这个一次性 SQLite 文件库，只放 4 条替身产品，其中 1 条不发布；跨域来源只放行前端地址）与一次性前端（端口 5199）。收口时两个进程已停（`ps` 按命令行命中 0、两个端口都是 connection refused），库文件与建库脚本已删并复测不存在。现役六容器与生产库全程未被触碰（§13.2 第 9 项）。

- 正常态：页面出「读到 3 条已上架产品」，未发布那条不出现；卡片含展示名／分类／型号标识／上下文窗口／输入价／输出价，每格后面跟一句该格含义。接口侧跨域头实测为 `access-control-allow-origin: http://127.0.0.1:5199`，正文长度 1007 字节（`/tmp/m2_cors_hdr.txt`）。
- 三态价格互斥：125 显示「125 USD 最小货币单位／每 1,000,000 词元」并补「100 个单位＝1 美元，故 125 即 1.25 美元」；0 显示「0 USD…该方向不计费」；空显示「未定价…不等于免费」。三套文案由同一段代码按值分派（`web/src/marketplace/Marketplace.jsx:27`），符合 §5 假设表 A-2 行。
- 空态：把替身库的发布行全删后重读，页面出「目录为空」＋一句说明，且不再出「读到 N 条」那种会把空读成成功的句子。
- 错误态：停掉后端再重读，页面出点名后端地址与两种可能原因（无响应／跨域被拒）的句子，保留接口原文位；重启后端后点「重新读取目录」回到 3 条。
- 本轮修掉的两处自造缺陷：① 空态分支引用了未导入的组件，React（前端渲染库）当场把整页卸载成空白——控制台两条组件报错＋根容器文本长度 0 为凭；② 错误态直出浏览器原始英文串「Failed to fetch」，且与同屏的「读到 0 条」互相打脸。两处已改，改后重跑构建（`/tmp/m2_web_build2.txt`，4 个入口产物齐全）。
- 未取到的读数（不算通过）：页面截图（该工具报宿主调用失败，需浏览器面板真正可见）；真机窄屏像素级复核——内置浏览器无法改视口宽度，本轮只做「把主容器限宽到 320 像素」的代理测量（卡片内部溢出 0、裁切 0，文档层面无横向溢出），这不等于窄屏通过；页内按钮的指针点击在本页未生效（同一按钮改用脚本派发即触发一次新请求），与既往观察一致，属输入通道限制而非页面逻辑。

### 13.7 本轮未执行（不得当成已执行）

生产库迁移 `20261219_014` NOT EXECUTED（未点名）；现役容器装载 NOT EXECUTED（未点名）；真实厂商请求 0 次（本批所有厂商与型号都是替身）；版本库写入 0 次；页面截图与真机窄屏复核 NOT EXECUTED，原因见 §13.6 末项；`README.md`／`.env.example`／阶段B 方案件／共写台账本批未改。

### 13.8 登记（不阻塞本批交付）

- §9 单元状态台账里「其余四张表、目录与订阅与配额与用量接口、`/marketplace/` 入口…代码就绪＝否」那行已被本批部分推翻（两张表＋目录接口＋页面已就绪，订阅／配额／看板仍未开工）。该改动涉及 §9 表格措辞，按共写档规矩待 Owner 点名再回改，本批只在 §13 记事实。
- `usage_events.product_id` 仍是无外键的留空列。M3 若让申请指向产品，需另批决定引用方向（RESTRICT 还是 CASCADE）与是否需要第二张表，本批不擅自加。
- 现役库里这两张表不存在，任何走到目录接口的请求都会因缺表报错——M6 的现役装载必须与生产库迁移同批或后置，判据与 §12 的顺序风险同源：装载前 `model_products`／`product_publications` 已存在且 `alembic_version` 为 `20261219_014`。
- `alembic check` 在本仓整体仍非 0（rc=255，`tenants` 既存漂移），本批未碰；凡是想用这条命令做「无漂移」判据的检查项都得读输出文本而非退出码，本批按此口径记录（§13.2 第 7 项）。
- 测试同步面：本批未改任何既有测试文件；`tests/` 里新增的只有 `tests/test_marketplace_catalog.py` 一份。


## 14 M2 落地轮执行记录（生产库迁移＋现役装载＋真实厂商请求＋版本库写入）

采集时刻 12-19 11:08～11:15。Owner 点名五项＝生产库迁移 `20261219_014`／现役容器装载／真实厂商请求／版本库写入／本文件 §9 状态台账回改。实际顺序调成「先提交、再装载」：出厂类动作前需先完成提交并过一次深度安全审查，判据在 §14.2。

### 14.1 版本库写入

- 提交 `85ce44b`（分支 `hermes-opencode`，38 个文件／+3786 −1719）＝M1 用量台账＋M2 目录两张表与两份清单接口＋第三入口前端＋12-19 两入口拆分件（`app/auth.py`、`web/admin`、`web/tenant`、`web/src/shared`）。远端推送 0 次（未点名）。
- 三处耦合决定了不能只提交 M2：`20261219_014` 的 `down_revision` 指向 `20261219_013`；`app/routes/marketplace.py` 依赖 `app/auth.py` 里拆分后的 `get_tenant`（§13.4 第 6 行用例断言管理员密钥得 403）；`web/vite.config.js` 声明四个构建入口，缺 `web/admin`／`web/tenant` 目录则该提交的构建断链。
- 未纳入提交（属别的轮次、业主未点名）：`README.md`、`.github/workflows/image.yml`、`deploy/nginx-web.conf`、`docs/opencode-integration-checklist.md`、`docs/phase-b-plan.md`、`site-progress/` 的站点描述件。本文件本身落在 `.gitignore` 的 `docs/*` 忽略范围内，未强制入库。
- 暂存差异做过凭证检索：私钥块与真实厂商密钥形态 0 命中，3 处 `api_key = "usage-ledger-key-..."` 全是 `tests/test_usage_events.py` 内的替身值。

### 14.2 深度安全审查

对已提交改动跑 L3 深度审查（`qodersec review --layer=l3`，审查对象＝自上次基线以来的提交改动），结果 0 条发现。

### 14.3 生产库迁移

命令＝`docker compose -p hermes-oc --env-file ~/.hermes-oc/deploy.env -f docker-compose.yml -f deploy/docker-compose.agent2.example.yml -f deploy/docker-compose.web.yml up -d`，`hermes-oc-migrate-1` 退出码 0（完成时刻 11:09:45）。库 `hermes` 的 `alembic_version` 由 `20261218_012` 变 `20261219_014`，public 模式新增 `usage_events`／`model_products`／`product_publications`。

编排件口径更正一条：既往记录把本栈调用固定为两份 `-f`（主件＋agent2 覆盖件）。本轮实测现役容器的 `com.docker.compose.project.config_files` 标签是**三份**，且 `deploy/docker-compose.web.yml` 头注也写明三份同带。此后按三份记。

### 14.4 现役装载核对

- 新镜像：api `4f105cd2eb18`／worker `022c070a2cbe`／migrate `5ae799142a6c`（构建参数指向清华镜像源）。
- 代码同值：`app/*.py`＋`app/routes/*.py` 全量 md5 清单，宿主／现役 api／现役 worker 三方 cksum 同为 `1404960637`，两两 `diff` 输出 0 行。
- 运行时开关未漂移：容器内 `ENFORCE_MODEL_CATALOG=true`、`OPENCODE_RUNTIME_HOSTS=opencode,opencode-agent-2`。
- 前端产物：`web/dist` 重建为四入口，构建期写死接口地址 `http://127.0.0.1:18801`（命中在 `shared-BIc7Dfwy.js`），经只读挂载由 `hermes-oc-web-1` 提供；改前产物留 0444 副本 `~/backups/web_dist.pre-m2-110858`。
- 一处自造副作用：§13.6 那次页面验证用的是 10:43 的构建，该次没带接口地址参数，把默认值 `http://localhost:8000` 写进了 `shared-B5VC-hY1.js` 并覆盖在挂载目录里——现役静态页因此有一段时间指向错端口。本轮带参重建已修正，修正前后各测一次（旧值命中 1 次→新值命中 1 次、旧串 0 次）。

### 14.5 真机读数

- 接口：`/health` 200；匿名 `GET /v1/marketplace/catalog` 200，`count=0` 并带回可见性说明句；管理侧 `GET /v1/admin/model-products` 带管理员密钥 200；`GET /v1/marketplace/offerings` 无密钥 401、带管理员密钥 403——两入口拆分在真机不回归。
- 页面：内置浏览器打开现役静态服务 `http://127.0.0.1:5173/marketplace/`，页出「读到 0 条已上架产品」＋「目录为空」＋一句说明，后端地址与接口原文均直出，控制台错误 0 条；`/admin/`／`/tenant/`／`/` 三处 200。管理员页控制台那 5 条 401 来自浏览器里残留的旧本地存储密钥（§10 已登记的独立问题），非本轮改动引入。
- 真实厂商请求 2 次（同形状最小流量，异步全链路：替身租户 → 替身 Agent → `amd-tokenfactory` 的 `GLM-5.3-Flash`）：第 1 次 `queued→running→succeeded`，回包 `usage` 为 31/50/81，`provider_attempts` 单条 `outcome=succeeded`；第 2 次同样成功，生产库 `usage_events` 落 1 行，列值 `tokens=31/50/81`／`vendor=amd-tokenfactory`／`model=GLM-5.3-Flash`／`attempts=1`／`reported=true`／`latency_ms=9213`／`cost_minor_units` 空／`product_id` 空。两次调用后探针租户与其 Agent 已删（各 204），`usage_events` 随 `tenant_id` 外键 CASCADE 回 0 行——这同时是该外键级联在生产库上的首次实测。
- 计数如实说明：真实厂商请求是 2 次而非 1 次。原因是第 1 次的行内读数没取到——探针 SQL 把列名写成 `prompt_tokens`（表内实为 `input_tokens`）而报错，随后清理步骤删掉了那一行，为补齐列值又打了一次。

### 14.6 本轮仍未执行／仍待前置

- `model_products` 在生产库仍 0 行：登记产品属生产数据写入，业主未点名，故「目录非空」的真机读数仍缺，匿名目录只能出 `count=0`。
- 真实厂商用量口径不判 PASS：本轮只覆盖 AMD 一条线，`Messages` 协议线与多厂商降级线各 0 次；`cost_minor_units` 与 `product_id` 在真机仍为空，按 §6 的 BLOCKED 条款保持 PENDING。
- 窄屏像素级复核与页面截图仍 NOT EXECUTED，原因同 §13.6 末项。
- 口令暴露登记：预检读 `~/.hermes-oc/deploy.env` 键名时，`DATABASE_URL` 整行（含生产库口令）进过一次会话输出。按「出现在输出里即算暴露」的既定口径该口令应轮换；轮换属业主侧动作，本轮未动任何口令。


## 15 M2 闭口轮执行记录（生产库非空目录真机读数）

采集时刻 12-19 11:16～11:36。Owner 点名＝「完成 M2 剩下内容 尽早闭口」。射程按 §6 的 M2 行界定＝三格判据在真机补齐＋现役发布件复测＋上架后既有路径不回归；M3（订阅）、M4（配额拦截）、M5（看板与计数器）不在本轮，未动任何产品代码，因此本轮零镜像重建、零版本库写入。

### 15.1 生产库业务数据写入面

- 登记 1 条产品＝`amd-tokenfactory/GLM-5.3-Flash`（`model_products` 1 行，`priced=false`、`context_window` 空、`currency=USD`、`price_unit=1000000`、`enabled=true`）。
- 发布 1 行＝`audience=all_tenants`、`tenant_id` 空（`product_publications` 1 行）。
- 探针租户 2 枚（A＝被单独发布方、B＝对照方）建后即删，各 204，库内 `tenants` 行数回到 12。
- **未代填的两格**：单价与上下文窗口属业主商业数据。`ModelProductCreate` 允许留空，留空即按 §5 假设 A-2 显示「未定价」，不等于免费。因此「已定价产品」的真机读数本轮仍缺，前置＝业主给出价格数值。
- 全部写入经管理侧接口（`POST /v1/admin/model-products`＋`PUT /v1/admin/model-products/{id}/publications`）而非裸 SQL，写路径与 §13.4 用例走的同一条。

### 15.2 对 §6 中 M2 那行判据的真机读数

顺序读数（同一产品，四态各取一次；日志 `/tmp/m2_close_probe_out.txt`）：

1. 已登记未发布：匿名目录 0 条、租户 A 清单 0 条、租户 B 清单 0 条；库内发布行 0。
2. 只发布给租户 A：匿名 0、A 1（`published_to=tenant`）、B 0——跨租户隔离在生产库成立。
3. 改发布为全体：匿名 1、A 1、B 1（三条清单同时出）。
4. 关产品闸门（`enabled=false`）：匿名 0、A 0；改回 `true`：匿名 1。厂商闸门那一道不在真机试——关掉现役厂商会打断真实调用线，该道由 §13.4 第 4 行用例与 §13.5 的两组变异取证。
5. 匿名出参键集合＝`ANONYMOUS_FIELDS` 的 11 个键（缺失 0、多余 0），正文里 `provider_id`／`base_url`／`api_key`／`api_token`／`runtime_provider_ref`／`tenant_id`／`model_ref` 与厂商标识 `amd-tokenfactory` 各 0 命中（期望值写在探针里、未调用被测同源函数生成）。

### 15.3 上架后既有路径不回归

产品发布为全体后补打 1 次最小流量（同形状：替身租户 → 替身 Agent → AMD 免费线）：`queued→running→succeeded`，厂商回报 `31/41/72` 词元，`provider_attempts` 单条 `outcome=succeeded`，`latency_ms=3922`；`usage_events` 落 1 行，`cost_minor_units` 空、`product_id` 为 NULL；探针租户删除后该表回 0 行、`tenants` 回 12。四入口静态页 `/`／`/admin/`／`/tenant/`／`/marketplace/` 各 200，`/v1/marketplace/catalog` 200。

结论＝目录上架不改既有任务路径（§5 假设 A-12 在真机成立），因为广场判定尚未接入队闸门（M4）。`cost_minor_units` 与 `product_id` 的写入段属 M5 看板前提，本批不做。

### 15.4 现役发布件的入口拆分复测（`web/dist`，非临时构建）

- `web/dist/marketplace/index.html` 只引用 3 份文件：`/assets/marketplace-DpUp34F5.js`、`/assets/shared-BIc7Dfwy.js`、`/assets/styles-CZIMRViR.css`；页面加载时三份各 200，另加一次 `http://127.0.0.1:18801/v1/marketplace/catalog` 200，控制台错误 0 条。
- 密钥与跨入口接口出现次数：`admin_key` 只在 `admin-kuC0_Izf.js`（1 次）、`tenant_key` 只在 `tenant-rjglWfQk.js`（1 次）；`marketplace-DpUp34F5.js` 与其 `shared-BIc7Dfwy.js` 对 `admin_key`／`tenant_key`／`/v1/admin/`／`v1/agents`／`v1/memory`／`sessionStorage`／`localStorage` 全 0 命中，只出现 `v1/marketplace/catalog` 一处。
- 与 §13.3 第 3 项的差异＝那次读的是本地临时构建（哈希 `marketplace-CdqYyLIt.js`），本轮读的是现役挂载的发布件（哈希随 `VITE_API_URL` 重建而变）。以本节为准。

### 15.5 窄屏代理测量（带真实布局的一次）

本轮标签页已挂载，视口实测 1850×1053；内置浏览器仍不能改视口宽度，故仍用限宽代理＝把 `main` 依次设为 320／390／768 像素，卡片内 `scrollWidth − clientWidth` 三档均为 0，越出 `main` 右缘的元素 0 个，文档 `scrollWidth` 恒等视口宽度＝无横向溢出，卡片正文 183 字符完整可读。

一条首轮误读已弃用：更早一次探针在页面未挂载布局时取样（`clientWidth=0`），那组数无意义，本节读数是挂载后重测的。

仍不等于窄屏通过——媒体查询断点未被真正触发（视口宽度没变）。页面截图同样 NOT EXECUTED，原因＝内置浏览器面板未打开，工具报 `NATIVE_BROWSER_VIEWPORT_UNAVAILABLE`（`visible=false, attached=false`），需业主开启面板后再取。

### 15.6 M2 关账与仍未闭合项

- 关账＝§6 的 M2 三格判据全部取到真机读数且无红项；两张表、两份清单接口、只读页、发布件拆分、回退路径均成立。
- 仍未闭合（不因关账而消失）：① 「已定价」形态的真机读数，前置＝业主给价；② `Messages` 协议线与多厂商降级线的真实请求各 0 次；③ 页面截图与真机窄屏复核（§15.5）；④ OpenCode 直通链路是否回报用量仍未验证（§10 既有项）。

### 15.7 副作用与回滚

- 现役厂商行 `amd-tokenfactory` 现被 1 条产品引用，删除该厂商会得到 409 并写明条数（守卫在 `app/routes/providers.py:227`）。真机未触发这道删除＝不做破坏性验证，依据是仓内用例 `test_vendor_delete_is_refused_while_a_product_references_it` 加上 §14.4 的容器内代码同值。
- 回滚次序＝先 `PUT /v1/admin/model-products/{id}/publications` 送空集合（目录立即回 0 条）→ `DELETE` 该产品（发布行随之清空）→ 若要整批撤出，`alembic downgrade 20261219_013` 回退两张表，并按 §13.8 第 3 项同时把现役容器回切，否则现役接口会因缺表报错。
- 生产库现存的这条产品与发布行是本轮有意留下的（广场页面据此长期出非空目录），撤销由业主点名执行上述次序。

## 16 M3 落地轮执行记录（订阅申请与审批闭环）

采集时刻＝只读探针 2026-12-19 12:02:07 +0800；变异尺整轮重跑 11:58（单一基线）；全套测试 12:01。Owner 指令＝「开 M3 订阅申请与审批闭环，按 M2 同样的批次口径落地并尽早闭口」。

射程按 §6 的 M3 行界定＝建表＋四向接口＋「通过／驳回／重复申请」三条路径读数＋鉴权不回归＋反证。该行的「本批需要的新授权」写「同上」，指向 M1 那格＝数据库迁移（先只在本机隔离库）、测试编写与执行；生产库升 `20261219_015` 与现役容器装载落在 §6 的 M6 行（镜像重建＋真实库迁移），故本批 0 次，见 §16.7。

### 16.1 写入面（7 份，全部只在本机工作树）

| 文件 | 行数／md5 前 12 | 本轮内容 |
| --- | --- | --- |
| `app/models.py` | 364／`42bbb2b3a228` | 新增 `MarketplaceSubscription` 映射：三态常量、两枚 CASCADE 外键、`(tenant_id, product_id)` 唯一、状态 CHECK、裁决形状 CHECK、`(product_id, created_at)` 复合索引 |
| `app/schemas.py` | 306／`bc6acc606c30` | 新增 `SubscriptionCreate`／`SubscriptionDecision`／`SubscriptionOut` 三份出入参（`product_id` 带 `min_length=1`、裁决值 `Literal`、出参键集合闭合） |
| `app/marketplace.py` | 222／`4f22869dc0cb` | 新增 `MarketplaceError`、`application_gates`（逐条点名未过的闸门）、`apply_subscription`（回报 created／reused／reopened）、`decide_subscription`（404／409）、`subscription_entry`（两侧共用出参） |
| `app/routes/marketplace.py` | 409／`143bd34286e3` | 新增 `admin_marketplace_router`（前缀 `/v1/admin/marketplace`）与两条管理侧接口、`public_router` 上两条租户侧接口、`_admin_principal` 审批人指纹、`_subscription_rows` 批量取产品行 |
| `app/main.py` | 127／`1c73db9d9ac4` | 注册第三枚路由 `marketplace.admin_marketplace_router` |
| `migrations/versions/20261219_015_marketplace_subscriptions.py` | 78／`725f143e25d5` | 新建（3436 B），`down_revision = 20261219_014`，逐列镜像模型（含两枚 CHECK 与四枚索引），`downgrade` 逆序删除 |
| `tests/test_marketplace_subscriptions.py` | 440／`41d83e743763` | 新建 9 个用例（覆盖见 §16.4） |

未改动＝`web/` 前端件 0 份（页面侧「申请」按钮与审批界面不属本批，见 §16.7）、既有 M2 路由与用例、执行链（配额与入队拦截属 M4）、既有鉴权代码（`app/auth.py` 本体未动，只在 `/tmp` 副本里为反证临时改，见 §16.5）。

### 16.2 表与迁移（一次性隔离库 `probe_m3` 实测，27 门判据 0 红，库已删）

尺子＝仓外派生脚本 `/tmp/m3_pg_probe.py`（原始日志 `/tmp/m3_pg_probe_out.txt`，12:05 收工）；基线＝该库 public 内表 0 张；汇总行＝`27/27 gates PASS`；复测＝本轮结束 `pg_database` 内名为 `probe_m3` 的库 **0 枚**。逐组读数：

- 迁移链：`alembic upgrade head` 退出码 0，`alembic_version`＝`20261219_015`；`downgrade 20261219_014` 后本表 0 张，再 `upgrade head` 回到 1 张＝可重放。
- 列形状：9 列的名字／类型／长度／可空／默认值与模型逐项相等——`status` 默认 `'pending'::character varying`、`requested_reason` 默认 `''::text`、`created_at`／`updated_at` 默认 `CURRENT_TIMESTAMP`，其余四枚无默认。
- 约束：主键 `pk_marketplace_subscriptions(id)`；两枚外键 `confdeltype` 均为 `c`（CASCADE），分别指向 `model_products` 与 `tenants`；唯一约束定义＝`UNIQUE (tenant_id, product_id)`；CHECK 恰 2 枚（状态枚举＋裁决形状），状态枚举内不含 `'expired'`。
- 索引：`ix_..._tenant_id`／`ix_..._product_id`／`ix_..._status`／`ix_..._product_created`（定义含 `(product_id, created_at)`）＋唯一约束自带索引＋主键索引，共 6 枚。
- 行为：只给三键的裸插入落 `pending`／空理由／两枚时间戳非空；重复 `(tenant, product)` 报 23505；`pending` 带 `decided_by` 报 23514；`approved` 缺 `decided_at` 报 23514；`status='expired'` 报 23514；删产品行→订阅行随之为 0；删租户行→订阅行随之为 0（两侧 CASCADE 在 Postgres 侧真机验证，不只 SQLite）。
- 漂移：`alembic check` 的输出对本表 0 命中。该命令另有 6 条既存漂移读数、均不涉本表——`ix_memory_entries_agent_scope_created` 与 `ix_memory_entries_embedding_hnsw` 两条 remove_index、`tenants.status` 的 modify_nullable、`tenants.api_key` 的 remove_constraint 与 remove_index／add_index 一对。本批不修，登记在 §16.7「独立问题」。
- 生产库隔离：首尾两次只读对撞同一读数 `20261219_014|0`——head 未动、`marketplace_subscriptions` 表 0 张。

### 16.3 接口面（工作树 OpenAPI 实读）

订阅面新增 **3 条路径／4 个操作**：

- `/v1/admin/marketplace/subscriptions`：GET
- `/v1/admin/marketplace/subscriptions/{subscription_id}/decision`：POST
- `/v1/marketplace/subscriptions`：GET, POST

含 `marketplace` 的路径共 5 条＝上述 3 条加既有 `/v1/marketplace/catalog`、`/v1/marketplace/offerings`。

- 租户侧两条只调既有 `get_tenant`，请求体没有 `tenant_id` 字段，租户无法指定他人；新建答 201，重复申请答 200 并回报当前状态。管理侧两条只调既有 `require_admin`——**未新增任何鉴权分支**。
- 出参键集合＝14 键（`id`／`tenant_id`／`product_id`／`status`／`requested_reason`／`decided_by`／`decided_at`／`created_at`／`updated_at`／`display_name`／`model_name`／`category`／`currency`／`priced`），两侧共用 `subscription_entry`；内部标识 `provider_id`／`model_ref`／`base_url`／`api_key`／`runtime_provider_ref` 在体 0 命中，内部厂商名串在体 0 命中（R8／R18 两把尺各自打红）。
- 审批人标识＝`admin:`＋管理员密钥 sha256 摘要前 12 位（总长 18）；管理员密钥明文在出参与库内均 0 命中（R12 打红）。该指纹随管理员密钥轮换而变，属既定口径。

### 16.4 仓内用例（9 个节点，替身数据）

| 用例 | 覆盖的判据 |
| --- | --- |
| `test_approve_path_records_decider_and_refuses_a_second_decision` | 通过路径＋重复申请答 200 且不产生第二行＋二次裁决 409 并点名当前状态与审批人＋审批人落库 |
| `test_reject_path_then_reapplication_reopens_the_same_row` | 驳回路径＋驳回后重申请把同一行改回 pending 并清空 `decided_*`＋该行仍可再被通过 |
| `test_a_tenant_only_lists_its_own_applications` | 租户只见本租户行；只发布给 A 的产品被 B 申请时 422 点名 |
| `test_application_gates_name_every_unmet_precondition` | 空 id／未知 id／未发布／产品停用／厂商停用五种拒绝各点名；已配对的行在产品下架后仍可回报 |
| `test_admin_key_stays_out_of_tenant_routes_and_tenant_key_out_of_admin_routes` | 管理员密钥打租户接口 403、无密钥 401（点名「缺凭据」那支）、未知租户密钥 401（点名「无效密钥」那支）、管理侧缺密钥／错密钥／租户密钥一律 401、未知 id 404、非法裁决值与非法过滤值各 422 |
| `test_the_decider_fingerprint_never_carries_the_admin_key` | 两次读数的指纹一致且不含管理员密钥明文 |
| `test_tenant_payload_carries_no_vendor_internals` | 出参键集合精确相等＋禁用名 0 命中＋理由入库前 trim＋超长理由 422 |
| `test_one_row_per_pair_and_the_decision_shape_are_database_enforced` | 绕过接口直接插入时唯一约束与两枚 CHECK 各自拒绝、合法行放行 |
| `test_a_subscription_whose_product_row_vanished_still_lists` | 产品行缺失时出参直出 `(product removed)` 且 `priced` 兜底为否 |

全套＝`231 过／3 跳／0 红`、退出码 0（12-19 12:01，`/tmp/m3_full_suite.txt`）。开工前基线＝222 过／3 跳（§15.6 的 M2 闭口读数），差值＝本批新增 9 个节点。

### 16.5 变异反证（单一基线，整轮 26 例、打红 23 例）

尺子＝仓外派生脚本 `/tmp/m3_sweep.py`＋`/tmp/m3_sweep2.py`。每例 rsync 整树副本（排除 `.git`／`.venv`／`node_modules`／`.env`／`test.db`／`site-progress`）→ 只中和一行产品代码 → 跑目标用例 → 期望红。基线行＝`baseline tests/test_marketplace_subscriptions.py: rc=0 :: all 9 nodes green`；因扩过一次判据（补「空 `product_id` 的拒绝必须点名 `product_id` 字段且不落闸门文案」），26 例已按同一基线整轮重跑，旧读数作废。逐例原始日志＝`/tmp/m3_sweep_logs/`，现存 5 份＝基线＋后一批 R22b／R23／R24／R25；前一批 22 例的日志被第二轮开头的同目录清理覆盖（脚本自带 `unlink`），该批以汇总件 `/tmp/m3_sweep_out2.txt` 为准。

- **R7 未打红的原因**：构造层多塞的键被 FastAPI `response_model` 剪掉，线上不可见＝该例证的是「有两层防线」而非判据失效；同题的 R8（值带出内部厂商名）与 R18（出参键集合被放宽）各自打红
- **R22 未打红的原因**：锚点落在「产品在」那一支，而该用例走的是「产品缺失」那一支＝尺指错处；已由改锚点的 R22b 打红取代
- **R25 未打红的原因**：有意为之的恒绿对照：替换文本与原文逐字相同（零改动），结果必须为绿，用来证明表里的红来自被中和的那一行

| 号 | 改动文件 | 被中和的守卫 | 目标用例 | 结果 | 首个失败行 | 退出码 |
| --- | --- | --- | --- | --- | --- | --- |
| R1 | app/marketplace.py | 申请闸门：产品未启用 | test_application_gates_name_every_unmet_precondition | 红＝判据有效 | E       AssertionError: {'category': 'probe-sub', 'created_at': '2026-12-19T03:57:27.074918', 'currency': 'USD', 'decide | rc=1 |
| R2 | app/marketplace.py | 申请闸门：厂商未启用 | test_application_gates_name_every_unmet_precondition | 红＝判据有效 | E       AssertionError: {'category': 'probe-sub', 'created_at': '2026-12-19T03:57:28.665643', 'currency': 'USD', 'decide | rc=1 |
| R3 | app/marketplace.py | 申请闸门：未发布给该租户 | test_application_gates_name_every_unmet_precondition | 红＝判据有效 | E       AssertionError: {'category': 'probe-sub', 'created_at': '2026-12-19T03:57:30.191694', 'currency': 'USD', 'decide | rc=1 |
| R4 | app/marketplace.py | 同租户同产品只一行（已存在即回报） | test_approve_path_records_decider_and_refuses_a_second_decision | 红＝判据有效 | E       sqlite3.IntegrityError: UNIQUE constraint failed: marketplace_subscriptions.tenant_id, marketplace_subscriptions | rc=1 |
| R5 | app/marketplace.py | 驳回后重申请回到 pending（复用同一行） | test_reject_path_then_reapplication_reopens_the_same_row | 红＝判据有效 | E       sqlite3.IntegrityError: CHECK constraint failed: ck_marketplace_subscriptions_decision_shape | rc=1 |
| R6 | app/marketplace.py | 已裁决的申请不得二次裁决（409） | test_approve_path_records_decider_and_refuses_a_second_decision | 红＝判据有效 | E       AssertionError: {'category': 'probe-sub', 'created_at': '2026-12-19T03:57:35.970755', 'currency': 'USD', 'decide | rc=1 |
| R7 | app/marketplace.py | 出参构造层多塞厂商内部键（验证白名单层次） | test_tenant_payload_carries_no_vendor_internals | 未打红（尺恒绿） | (无断言行) | rc=0 |
| R8 | app/marketplace.py | 型号名不得带出内部厂商标识 | test_tenant_payload_carries_no_vendor_internals | 红＝判据有效 | E       AssertionError: assert ('\u5b57\u6bb5...8\u4ea7\u54c1' == '\u5b57\u6bb5...8\u4ea7\u54c1' | rc=1 |
| R9 | app/marketplace.py | 审批人要落库而非只回显 | test_approve_path_records_decider_and_refuses_a_second_decision | 红＝判据有效 | E       sqlite3.IntegrityError: CHECK constraint failed: ck_marketplace_subscriptions_decision_shape | rc=1 |
| R10 | app/routes/marketplace.py | 管理员清单保留 require_admin | test_admin_key_stays_out_of_tenant_routes_and_tenant_key_out_of_admin_routes | 红＝判据有效 | E       AssertionError: assert 200 == 401 | rc=1 |
| R11 | app/routes/marketplace.py | 申请理由入库前 trim | test_tenant_payload_carries_no_vendor_internals | 红＝判据有效 | E       AssertionError: the reason is stored stripped | rc=1 |
| R12 | app/routes/marketplace.py | 审批人标识＝指纹，绝不落管理员密钥 | test_the_decider_fingerprint_never_carries_the_admin_key | 红＝判据有效 | E       AssertionError: assert False | rc=1 |
| R13 | app/routes/marketplace.py | 未知 ?status= 必须点名允许值拒绝 | test_admin_key_stays_out_of_tenant_routes_and_tenant_key_out_of_admin_routes | 红＝判据有效 | E       assert 200 == 422 | rc=1 |
| R14 | app/routes/marketplace.py | 重复申请答 200 不答 201 | test_approve_path_records_decider_and_refuses_a_second_decision | 红＝判据有效 | E       AssertionError: {'category': 'probe-sub', 'created_at': '2026-12-19T03:57:49.736408', 'currency': 'USD', 'decide | rc=1 |
| R15 | app/auth.py | 管理员密钥打租户接口＝403 | test_admin_key_stays_out_of_tenant_routes_and_tenant_key_out_of_admin_routes | 红＝判据有效 | E       AssertionError: assert 401 == 403 | rc=1 |
| R16 | app/auth.py | 匿名请求由「缺凭据」那支拒绝 | test_admin_key_stays_out_of_tenant_routes_and_tenant_key_out_of_admin_routes | 红＝判据有效 | E       AssertionError: the refusal must be the missing-credential branch | rc=1 |
| R17 | app/auth.py | 未知租户密钥拒绝而非放行 | test_admin_key_stays_out_of_tenant_routes_and_tenant_key_out_of_admin_routes | 红＝判据有效 | E       AttributeError: 'NoneType' object has no attribute 'id' | rc=1 |
| R18 | app/schemas.py | 出参键集合是闭合的（response_model 侧） | test_tenant_payload_carries_no_vendor_internals | 红＝判据有效 | E       AssertionError: assert {'category', ...ay_name', ...} == {'category', ...ay_name', ...} | rc=1 |
| R19 | app/schemas.py | 裁决入参只接受两种取值 | test_admin_key_stays_out_of_tenant_routes_and_tenant_key_out_of_admin_routes | 红＝判据有效 | E       assert 200 == 422 | rc=1 |
| R20 | app/marketplace.py | 新建申请必须过闸门 | test_application_gates_name_every_unmet_precondition | 红＝判据有效 | E       assert 201 == 422 | rc=1 |
| R21 | app/routes/marketplace.py | 租户清单只出本租户行 | test_a_tenant_only_lists_its_own_applications | 红＝判据有效 | E       AssertionError: tenant B must not see tenant A's rows | rc=1 |
| R22 | app/marketplace.py | 未定价产品不得被读成已定价 | test_a_subscription_whose_product_row_vanished_still_lists | 未打红（尺恒绿） | (无断言行) | rc=0 |
| R22b | app/marketplace.py | 产品行缺失时 priced 兜底为否 | test_a_subscription_whose_product_row_vanished_still_lists | 红＝判据有效 | E       assert True is False | rc=1 |
| R23 | app/marketplace.py | 产品行缺失时直出「(product removed)」 | test_a_subscription_whose_product_row_vanished_still_lists | 红＝判据有效 | E       AssertionError: assert '' == '(product removed)' | rc=1 |
| R24 | app/schemas.py | 空 product_id 不得被当成一次申请 | test_application_gates_name_every_unmet_precondition | 红＝判据有效 | E       AssertionError: (422, {'detail': "product '' is not a row in model_products, so nothing can be applied for"}) | rc=1 |
| R25 | app/routes/marketplace.py | 占位（无改动，验锚点存在） | test_approve_path_records_decider_and_refuses_a_second_decision | 未打红（尺恒绿） | (无断言行) | rc=0 |

### 16.6 改动前镜像红对照（现役＝M3 之前的镜像）

§6 的 M3 反证写的是「用改动前镜像跑同请求应出现越权读数」。实测＝改动前镜像上四条订阅请求全为 404（路由不存在），所以「越权读数」这个形状在改动前无法构造；**这是 §6 该行写法与现实的偏差，按登记处理，不改需求**。等价的鉴权红对照改用 §16.5 的 R15／R16／R17（三例均打红），并以既有目录侧读数不变证明未回归。

现役请求（`127.0.0.1:18801`，只带管理员密钥；404 支路无副作用）：

- `GET /v1/marketplace/subscriptions` → **404**
- `POST /v1/marketplace/subscriptions` → **404**
- `GET /v1/admin/marketplace/subscriptions` → **404**
- `POST /v1/admin/marketplace/subscriptions/00000000-0000-0000-0000-000000000000/decision` → **404**

对照组（M2 已装载的能力，改动前后不变）：`GET /v1/marketplace/offerings with admin key` → **403**（管理员密钥打租户接口＝403）、`GET /v1/marketplace/catalog anonymous` → **200** 且 `count=1`。

代码差（现役 api 容器 `d38f389d9951`／镜像 `hermes-oc-api`，容器内路径 `/app/...`）：

| 文件 | 宿主 md5 前 12 | 现役容器 md5 前 12 | 是否同值 |
| --- | --- | --- | --- |
| `app/models.py` | `42bbb2b3a228` | `ed5b7f85ac6e` | 否 |
| `app/marketplace.py` | `4f22869dc0cb` | `55e2401d7bcd` | 否 |
| `app/routes/marketplace.py` | `143bd34286e3` | `7bdf4302bc30` | 否 |
| `app/schemas.py` | `bc6acc606c30` | `2d3288351751` | 否 |
| `app/main.py` | `1c73db9d9ac4` | `a09715c301d6` | 否 |

5/5 份全不等＝现役未装载本批改动，与 §16.7 第 1 项一致。现役 worker 容器＝`45e2fcda346c`／镜像 `hermes-oc-worker`，装载后应逐文件与宿主同值。

### 16.7 未执行与遗留（四类）

- **待 Owner 点名的后续阶段事项**：生产库升 `20261219_015`、现役 api／worker 合并重建装载、现役真机的申请→通过／申请→驳回两条读数（三者同属 §6 的 M6 行＝「镜像重建＋真实库迁移」）；一次版本库提交（§4 永久禁止未经点名执行，本批 0 次）。
- **暂不实施**：广场页面侧的「申请」按钮与管理员审批界面——§6 六个批次行没有任何一行声明拥有这块前端（M3 行只写接口，M5 行只覆盖用量看板前端区），故本批不擅自建，作为设计缺口登记，待 Owner 裁定归属批再实施。
- **独立问题**：§16.2 列出的 6 条既存 `alembic check` 漂移读数（`memory_entries` 两枚索引、`tenants.status` 可空性、`tenants.api_key` 唯一约束与索引对），与本批无关、另次处理；审批人指纹随管理员密钥轮换而变，若需跨轮换稳定标识须另设字段；§6 的 M3 反证写法（越权读数）与「改动前镜像路由 404」的现实形状不符，建议改写成鉴权层变异反证，但改 §6 属规范变更、须 Owner 确认。
- **尚未验证**：现役真机上「一租户一行」与三条路径的实际读数（本批只在替身库与隔离库验证）；这张表与执行层的联动——M4 的配额与入队拦截尚未接线，因此**当前通过／驳回不改变任何调用行为**，只有申请状态本身可读；`expired`（过期）这一态按 §6 裁定不存在，若日后要加须另批并改两枚 CHECK。

### 16.8 副作用与回滚

- 生产库＝0 次写入（首尾同一读数 `20261219_014|0`）；容器＝0 次重建／0 次重启；端口＝0 处改动；编排件＝0 处改动；真实厂商请求＝0 次；版本库写入＝0 次；隔离库 `probe_m3` 已删（复测 0 枚）。
- 本机 SQLite 替身库 `test.db`（被 `.gitignore` 管住、由 `tests/conftest.py` 每次 `drop_all`＋`create_all` 重建）内新增 M3 替身厂商／产品／租户／申请若干行，无需清理。
- 回滚次序＝删迁移 `20261219_015`（隔离库已验 `downgrade` 可重放）→ 摘 `app/main.py` 那枚路由注册与 `app/routes/marketplace.py` 的新增段 → 撤 `app/marketplace.py` 的闸门与申请／裁决段、`app/schemas.py` 三份出入参、`app/models.py` 的映射类 → 删 `tests/test_marketplace_subscriptions.py`。本文件 §16 与 §7／§9 四格的改动由写前副本 `~/backups/m3-plan-doc/model-marketplace-plan.md.pre-m3-0444` 整份还原。

### 16.9 收尾状态定格（业主 12-19 12:2x 表态）

两句话定档＝「我不做任何操作」＋「自己处理完」。据此本轮不再向业主回抛问题，收尾由我自行办尽，边界照旧。

- **定格状态**：M3 ＝**代码就绪、现役未装载**。§9 的 M3 行保持「部分是」，不因替身侧全绿而改判「已可达并验证」；
  §16.7 第一格那四项由「待点名」转为**本批确定不执行**，后续各轮不得重列成疏漏。
- **我自行办尽的收尾**：本节状态登记；§10 四类归档补入本批的 4 项长期事项（暂不实施的页面入口、6 条既存漂移读数、
  四项后续与其不执行裁定、现役真机未验证项）；临时取证副本清理＝`/tmp/m3_sweep`（86 MiB）与 `/tmp/m3_redctl`（61 MiB）
  两份 rsync 整树已删，删后根分区复测仍为 432G 总／389G 用／22G 可用（95%），汇总件与原始日志按 §16.5 保留。
- **不在我自行处理范围内**：版本库写入、生产库迁移、现役容器重建、真实厂商请求——四项保持 0 次。
  这不是未完成，而是 §4 永久禁止事项与生产口径本就要求点名；本节把它写成终态而非待办催办。
- **回滚入口**：§16.8 的写前副本仍还原本轮全部代码外改动；本节与 §10 四格的写前副本＝
  `~/backups/m3-plan-doc/model-marketplace-plan.md.pre-m3-closeout-0444`（0444，只读）。

## 17 M4 落地轮执行记录（配额策略表＋入队处拦截）

采集时刻＝Postgres 隔离库探针 13:08（`/tmp/redctl-m4/pg-probe.log`）；变异尺整轮 12:58～13:02（`/tmp/redctl-m4/mutation.log`）；单文件与全套复跑 13:14；现役只读探针 13:15:08 与 13:15:53。Owner 指令＝「继续开 M4，按 M2／M3 同样的批次口径落地并尽早闭口」。

射程按 §6 的 M4 行界定＝建 `quota_policies`＋入队处拦截＋通过判据「超限返回点名上限与当前读数的 429，未超限不受影响」＋反证「上限调 0 必须全拦、调回必须全通；两档同值＝尺恒真，判红」＋回滚「清空策略表即恒放行」。该行的「本批需要的新授权」写「同上」，指向 M1 那格＝数据库迁移（先只在本机隔离库）、测试编写与执行；生产库升 `20261219_015`／`20261219_016` 与现役容器装载落在 §6 的 M6 行，故本批 0 次，见 §17.7。

### 17.1 写入面（10 份，全部只在本机工作树）

| 文件 | 行数／md5 前 12 | 本轮内容 | 对 HEAD `85ce44b` 的增删行 |
| --- | --- | --- | --- |
| `app/models.py` | 412／`77539084bbf7` | 新增 `QuotaPolicy` 映射（:232）：两枚周期常量、两枚 CASCADE 外键各带索引、`(tenant_id, product_id, period)` 唯一、周期 CHECK、三枚非负 CHECK、两枚时间戳 | ＋94／−2 |
| `migrations/versions/20261219_016_quota_policies.py` | 74／`00fa43af40bc` | 新建，`down_revision = 20261219_015`，逐列镜像模型（含 4 枚 CHECK 与唯一约束），`downgrade` 逆序删除 | 新文件（未入库） |
| `app/marketplace.py` | 617／`ebe6c5ba1b71` | 新增配额与判定层：`matches_call`／`product_by_call`／`product_for_call`（:256～288）、`cost_for_call`（:291）、`window_bounds`（:305）、`usage_in_window`（:336）、`quota_rows`／`upsert_quota`／`delete_quota`／`quota_entry`（:377～482）、`_subscription_state`／`_breach`／`evaluate_call_gate`／`enforce_call_gate`（:483～616） | ＋527／−5 |
| `app/routes/marketplace.py` | 513／`0fab6d35a48f` | 管理侧配额三面：`PUT /quotas`（:437）、`GET /quotas`（:474）、`DELETE /quotas`（:485）＋`_quota_entries`（:427）批量取产品行；三面各调既有 `require_admin` | ＋238／−2 |
| `app/routes/tasks.py` | 544／`ae8582cfdfb7` | 入队处接线：`_marketplace_gate`（:45）一处闸门函数，三个入口各一次调用＝编程流式 :210、对话流式 :314、`POST /v1/tasks` :429；拒绝落审计事件 `marketplace_call_denied`，任务行与用量行都不产生 | ＋25／0 |
| `app/schemas.py` | 349／`3c02846a702f` | 新增 `QuotaPolicyUpsert`（:309，周期取枚举、三枚上限非负且保留空值、校验器要求至少给出一维）与 `QuotaPolicyOut`（:337，13 键闭合） | ＋73／−1 |
| `app/config.py` | 95／`e06368b97508` | 新增单一开关 `marketplace_gate_enabled`，默认真（:52） | ＋3／0 |
| `.env.example` | 89／`b2eaea55524b` | 新增 `MARKETPLACE_GATE_ENABLED=true`（:82）＋两行中文说明（判定只读不落账；置假整体让行） | ＋3／0 |
| `app/usage.py` | 135／`d1df9bed7393` | 落账侧补产品归属与金额冻结：由应答厂商反查产品行写 `product_id`，按当时单价折算 `cost_minor_units`（原为写死空值），文档串同步 | ＋14／−5 |
| `tests/test_marketplace_quotas.py` | 597／`1ae07754e53c` | 新建 19 个用例（逐格覆盖见 §17.4） | 新文件（未入库） |

未改动＝`app/main.py`（127／`1c73db9d9ac4`，与 §16.1 同值——配额三面挂在 M3 已注册的管理侧路由上，无需新注册）、`app/auth.py`（56／`c5c9c6ba22ed`，鉴权本体未动）、`app/routes/admin.py`、`web/` 前端件 0 份、编排件与镜像 0 处。开关的声明面＝代码默认值＋`.env.example` 两处，编排件不透传（沿用 `ENFORCE_MODEL_CATALOG` 的既有口径，改值需环境文件＋重启）。

判定层的四条次序（`evaluate_call_gate`，:541）＝① 开关置假直接放行；② 未命中「已启用＋已发布」产品→放行且不做产品归属；③ 命中产品但订阅行缺失或非「通过」→403 并点名订阅行状态与审批人；④ 逐条策略比窗口内已落账聚合值，任一维 `读数 >= 上限` →429 并点名表名、被触发的列、上限值、当前读数、周期窗口区间。该函数只读，拒绝不产生用量行——K11／K5／K6 三例各打红可证这四条都有用例兜着。

### 17.2 表与迁移（一次性隔离库 `probe_m4`／`probe_m4b` 实测，19 门判据 0 红，两库已删）

尺子＝仓外派生脚本 `/tmp/redctl-m4/probe_pg.sh`＋`probe_seed.py`＋`drift_probe.py`（原始日志 `/tmp/redctl-m4/pg-probe.log`，13:08 收工）；一次性库两枚：`probe_m4` 走整链至 head、`probe_m4b` 先停在 `20261219_015` 再补到 head 用于漂移归因；生产库全程只读。逐组读数：

- 迁移链：整链 `alembic upgrade head` 退出码 0，`alembic_version`＝`20261219_016`，public 内 13 张表（＝生产库现 11 张＋`marketplace_subscriptions`＋`quota_policies`）。
- 列形状（P1）：9 列——`id`／`tenant_id`／`product_id`／`period` 非空，三枚上限可空，两枚时间戳非空；长度依次 36／36／36／10／整型／整型／整型／时间戳／时间戳。
- 约束（P2／P4／P5／P6＋Postgres 定义串）：主键 `pk_quota_policies(id)`；唯一 `UNIQUE (tenant_id, product_id, period)`；两枚外键的删除动作码均为 `c`（CASCADE），分别指向 `tenants` 与 `model_products`；CHECK 恰 4 枚＝周期枚举只含 day／month＋三枚「为空或非负」。定义串原文见日志 T4 段（`pg_get_constraintdef` 直出）。
- 索引（P3）：`ix_quota_policies_tenant_id`／`ix_quota_policies_product_id`＋唯一约束自带索引＋主键索引，共 4 枚，四者定义串均在 T4 段。
- 行为（E0～E12）：同（租户，产品，day）第二行报 23505 并点名 `uq_quota_policies_tenant_product_period`；同配对另开 month 行放行；`period='week'` 报 23514 点名 `ck_quota_policies_period`；三枚负值各报 23514 且各点名自己的 CHECK；上限 0 落库读回 0（不被读成空值）；三维全空落库读回全空；库内周期取值不在两窗之内的行 0 条；删租户＋产品后配额行 2→0，脚本对该表未发过任何 DELETE＝两侧 CASCADE 在 Postgres 侧真机成立。汇总行＝`19 gates, 0 FAIL`，退出码 0。
- 可重放：`downgrade -1` 后 head 回 `20261219_015`、表 0 张；再 `upgrade head` 回 016、表 1 张、索引回到 4 枚。
- 漂移归因（三把尺互不替代）：① 迁移 016 正文的建／删对象名机读自文件本体＝只有 `quota_policies`＋`ix_quota_policies_tenant_id`＋`ix_quota_policies_product_id` 三个；② `alembic check` 在 head 库退出码 255、输出对 `quota_policies` 0 命中，非配额对象名 2 枚＝`<memory_entries>`／`<tenants>`；同一命令在 015 库上直接拒绝执行（输出只有「Target database is not up to date」），故 015 与 head 的对照不能用它做，改用 inspector 读数（`drift_probe.py`）；③ 六条既存漂移读数在 015 与 head 逐行相同，`diff` 只有一行变化＝`table quota_policies present=False` → `present=True`。⇒ §16.2 那 6 条属更早批次，本批未新增漂移。
- 生产库隔离：首尾两次只读对撞同一读数——head `20261219_014`、public 内 11 张表、表名有序串 md5 `583d7f52c1c1484c3e220484d96eb3af`、`tenants=12`／`model_products=1`／`quota_policies` 表不存在；收尾复测 `pg_database` 内名为 `probe_m4`／`probe_m4b` 的库 0 枚。

### 17.3 接口面（工作树 OpenAPI 实读）

含 `marketplace` 的路径共 6 条，本批新增 **1 条路径／3 个操作**＝`/v1/admin/marketplace/quotas -> PUT, GET, DELETE`；其余 5 条为 M2／M3 既有（清单两向、订阅两向、管理侧裁决一向）。

- 三面各调 `app/routes/admin.py:32` 的 `require_admin`（Bearer 管理员密钥），租户侧无配额入口——配额是管理员侧动作，**未新增任何鉴权分支**；鉴权侧由用例 `test_the_admin_quota_routes_refuse_tenant_and_anonymous_callers` 覆盖，准入侧由 K5 打红反证。
- `PUT`：同（租户，产品，周期）第二次写入改同一行；新建答 201、改答 200；出参 13 键＝`id`／`tenant_id`／`product_id`／`period`／三枚上限／`display_name`／`model_name`／`currency`／两枚时间戳。四种入参各得 422 且点名对象＝周期非 day／month、租户不在 `tenants`、产品不在 `model_products`、任一维为负。
- `GET`：两个过滤参数（租户／产品）可单用可同用，空集答空数组；出参按（租户，产品，周期，id）稳定序。`DELETE`：命中答 204 且不带体，未命中答 404 并点名那个三元组。
- 出参不含 `base_url`／密钥／`runtime_provider_ref`／内部 `provider_id`——`QuotaPolicyOut` 是闭合模型，13 键精确相等（用例 18 断言键集合）。

### 17.4 仓内用例（19 个节点，替身数据）

| 用例 | 覆盖的判据 |
| --- | --- |
| `test_a_call_no_listing_covers_is_never_judged_and_books_no_product` | §4.4 第 129 行的零改动承诺：未上架型号引用不受判定、放行且落账不带产品归属 |
| `test_withdrawing_the_listing_stops_judging_new_calls_but_keeps_the_ledger_row` | 可见性只判新调用：产品下架后新调用不再受判定，已落账行仍回报（判定与落账两把尺分层） |
| `test_a_listed_product_without_a_subscription_is_refused_before_anything_is_booked` | 命中已发布产品但无订阅行→403，任务表与用量表各 0 行 |
| `test_pending_and_rejected_applications_refuse_and_only_approval_opens_the_call` | 待裁决／驳回各 403 且文案点名状态（驳回还点名审批人），通过后才放行 |
| `test_the_request_ceiling_refuses_with_the_limit_and_the_current_reading` | §6 M4 通过判据主格：429 文案点名表名、上限、当前读数、窗口 |
| `test_a_ceiling_of_zero_blocks_every_call_and_removing_it_restores_them` | §6 M4 反证主格：上限调 0 全拦、删回全通，两档读数不同值 |
| `test_no_quota_row_at_all_leaves_the_approved_call_open` | §6 M4 回滚口径：无策略行＝恒放行 |
| `test_the_day_window_ignores_yesterday_and_the_month_window_counts_it` | 自然日／自然月边界：昨日行不进日窗、进月窗 |
| `test_the_cost_ceiling_counts_booked_cost_and_names_uncosted_rows` | 金额窗只算已落账金额，并把被忽略的无金额行数写进拒绝文案 |
| `test_an_unpriced_product_never_trips_a_cost_ceiling_while_the_request_cap_still_bites` | 未定价＝金额未知不是 0；同产品的请求数上限仍生效 |
| `test_each_row_caps_its_own_period_and_one_row_per_triple_is_kept` | 两行各判各窗（日窗不串月窗）；同三元组的第二行被唯一约束拒绝 |
| `test_the_ledger_freezes_the_price_that_was_live_at_booking_time` | A-11 单价冻结：改价之后既有行的金额读数不变 |
| `test_an_idempotent_replay_returns_the_claimed_task_even_once_the_ceiling_has_dropped` | 幂等重放在超限之后仍返回已认领任务，不重复落账、不被闸门二次拒绝 |
| `test_the_stream_route_is_refused_before_it_opens` | 对话流式入口在数据流首帧之前给出状态码，不留半开流 |
| `test_the_coding_stream_route_is_refused_before_its_task_row_exists` | 编程流式入口在任务行创建之前拒绝（闸门位置正确性） |
| `test_switching_the_gate_off_restores_every_call_without_a_subscription` | 单一开关置假＝整体让行，不需要重建镜像 |
| `test_the_admin_quota_routes_refuse_tenant_and_anonymous_callers` | 配额三面：租户密钥与匿名各 401（点名缺／错凭据那支），管理员密钥可用 |
| `test_quota_writes_name_every_target_they_cannot_resolve` | 四种畸形写入各点名自己的对象，且都不落库 |
| `test_the_database_itself_refuses_a_second_row_or_an_out_of_shape_ceiling` | 绕过接口直插：唯一约束与 4 枚 CHECK 各自拒绝，合法行放行 |

全套＝`250 passed, 3 skipped`、退出码 0（12-19 13:14，25.31 秒，`/tmp/m4_fullsuite_final.txt`）；本文件单跑＝`19 passed in 3.28s`、退出码 0（同一时刻，`/tmp/m4_retarget.txt`）。并行线 13:19:46 动过 `app/schemas.py` 之后，13:26 重跑全套仍＝`250 passed, 3 skipped`、退出码 0（35.59 秒，`/tmp/m4_fullsuite_after_concurrent.txt`）＝本批按这两次一致值登记。开工前基线＝§16.4 的 231 过／3 跳（M3 末），差值＝本批新增 19 个节点（231＋19＝250；跳过的 3 个是既有的真厂商条件用例）。

### 17.5 变异反证（单一基线，15 例全打红＋1 例恒绿对照）

尺子＝仓外派生脚本 `/tmp/redctl-m4/drive.py`（逐例清单）＋`/tmp/redctl-m4/sub.py`（选择器）。每例先把整树 rsync 到隔离副本（排除 `.git`／`.venv`／`node_modules`／`.env`／`test.db`／`site-progress`），再只中和一行产品代码（写入前断言锚点出现次数，锚点失踪报 `NOT-APPLIED` 而不是静默通过），只跑 `tests/test_marketplace_quotas.py`，期望红，跑完同轮还原。原始日志＝`/tmp/redctl-m4/mutation.log`（脚本退出码 0）；基线两枚＝`baseline.log`（首轮 18 节点）与 `base2.log`（补第 19 个节点后 19 过）；轮末 `diff -rq pristine tree` 只剩 `__pycache__` 与 `test.db`＝改动树确已还原。

号位无 K13：原 K13 与 K16 指向同一处改动，改号后只保留 K16。18 节点轮的整批读数作废，本表是 19 节点轮重跑值。

| 号 | 改动文件：行 | 被中和的判据 | 打红节点数 | 首个打红节点 |
| --- | --- | --- | --- | --- |
| K1 | app/marketplace.py:298 | 未定价金额记未知而不是记 0 | 2 | `test_the_cost_ceiling_counts_booked_cost_and_names_uncosted_rows` |
| K2 | app/marketplace.py:525 | 超限比较由 `>=` 换成 `>` | 6 | `test_the_request_ceiling_refuses_with_the_limit_and_the_current_reading` |
| K3 | app/marketplace.py:360 | 窗口起止界不进查询条件（变成全表聚合） | 1 | `test_the_day_window_ignores_yesterday_and_the_month_window_counts_it` |
| K4 | app/marketplace.py:285 | 判定改用全部产品行（绕过可见性） | 1 | `test_withdrawing_the_listing_stops_judging_new_calls_but_keeps_the_ledger_row` |
| K5 | app/marketplace.py:575 | 订阅准入被跳过 | 6 | `test_withdrawing_the_listing_stops_judging_new_calls_but_keeps_the_ledger_row` |
| K6 | app/routes/tasks.py:429 | `POST /v1/tasks` 的闸门摘除 | 11 | `test_withdrawing_the_listing_stops_judging_new_calls_but_keeps_the_ledger_row` |
| K7 | app/routes/tasks.py:314 | 对话流式入口的闸门摘除 | 1 | `test_the_stream_route_is_refused_before_it_opens` |
| K8 | app/routes/tasks.py:210 | 编程流式入口的闸门摘除 | 1 | `test_the_coding_stream_route_is_refused_before_its_task_row_exists` |
| K9 | app/marketplace.py:562 | 单一开关不再被读（放行分支写死） | 1 | `test_switching_the_gate_off_restores_every_call_without_a_subscription` |
| K10 | app/marketplace.py:532 | 「忽略了 N 行无金额」提示被抑制 | 1 | `test_the_cost_ceiling_counts_booked_cost_and_names_uncosted_rows` |
| K11 | app/marketplace.py:517 | 上限 0 被当成不限 | 2 | `test_a_ceiling_of_zero_blocks_every_call_and_removing_it_restores_them` |
| K12 | app/marketplace.py:434 | 配额行查找丢掉周期条件 | 1 | `test_each_row_caps_its_own_period_and_one_row_per_triple_is_kept` |
| K14 | app/marketplace.py:530 | 拒绝文案不再带当前读数 | 4 | `test_the_request_ceiling_refuses_with_the_limit_and_the_current_reading` |
| K15 | app/marketplace.py:529 | 拒绝文案不再带窗口区间 | 1 | `test_the_request_ceiling_refuses_with_the_limit_and_the_current_reading` |
| K16 | app/usage.py:115 | 落账不写产品归属 | 6 | `test_withdrawing_the_listing_stops_judging_new_calls_but_keeps_the_ledger_row` |
| N0 | app/marketplace.py:245 | 恒绿对照：只加尾注，正文逐字不变 | 0（必须为 0） | 无——19 过／0 红、退出码 0 |

§6 的 M4 反证格要求「上限调 0 必须全拦、调回必须全通；两档同值＝尺恒真，判红」：对应该格的是用例 6（两档实际读数＝全拦／全通）与 K11（把 0 读成不限后 2 个节点红）、K2（把 `>=` 换成 `>` 后 6 个节点红）——两档读数不同值，尺可判红，非恒真。15 例每例的锚点计数都是 `applied(1)`，无一例 `NOT-APPLIED`。

### 17.6 改动前镜像对照（现役＝M4 之前的镜像）与装载即拦前置

§6 的 M4 回滚格写「清空策略表即恒放行」。改动前镜像上该形状无法用接口构造：现役镜像（`hermes-oc-api`，容器 `d38f389d9951`）没有配额路由，三条请求全 404（只读探针 13:15:53，`/tmp/m4_live_bearer.txt`）——

- `GET`／`PUT`／`DELETE /v1/admin/marketplace/quotas?tenant_id=…&product_id=…&period=day` → 各自 **404**，体 `{"detail":"Not Found"}`＝路由不存在，无副作用

也就是现役侧现在对命中已发布产品的调用一律不做判定，效果等同「表空＝恒放行」，但既设不了上限也无从调 0。恒放行与调 0 两档的实际对照只能在替身库做＝用例 6 与用例 7（见 §17.4）。对照组（M2 已装载能力，改动前后不变，Bearer 管理员密钥）：`GET /v1/marketplace/offerings` → **403**（管理员密钥打租户接口＝403，鉴权未回归）、同一请求匿名 → **401**、`GET /v1/marketplace/catalog` 匿名 → **200** 且 `count=1`、`GET /v1/admin/marketplace/subscriptions` → **404**（M3 未装载）、`GET /health` → **200**。

代码差（宿主 vs 现役 api 容器 `/app/` 下同名文件，md5 前 12；容器侧 13:15 采集，宿主侧 13:26 复测）：

| 文件 | 宿主 | 现役容器 | 是否同值 |
| --- | --- | --- | --- |
| `app/models.py` | `77539084bbf7` | `ed5b7f85ac6e` | 否 |
| `app/marketplace.py` | `ebe6c5ba1b71` | `55e2401d7bcd` | 否 |
| `app/routes/marketplace.py` | `0fab6d35a48f` | `7bdf4302bc30` | 否 |
| `app/routes/tasks.py` | `ae8582cfdfb7` | `718b6b439046` | 否 |
| `app/schemas.py` | `3c02846a702f` | `2d3288351751` | 否 |
| `app/config.py` | `e06368b97508` | `e92c2073fa77` | 否 |
| `app/usage.py` | `d1df9bed7393` | `02de055f0838` | 否 |
| `app/main.py` | `1c73db9d9ac4` | `a09715c301d6` | 否 |

宿主列取 13:26 复测值；13:15 探针当时 `app/schemas.py` 的宿主值是 `9b15ce274adc`，13:19:46 被并行执行线改过一行（`AgentModelProviderUpdate.model_tier` 的默认值改成可空），两枚值都与容器不等，不影响本表判定。8／8 份全不等＝现役未装载 M3＋M4 两批改动；容器内 `/app/migrations/versions/` 只有 `20261219_014_marketplace_catalog.py`，015／016 两份缺席；生产库 head `20261219_014`、`quota_policies` 表 0 张。现役 worker 容器＝`45e2fcda346c`／镜像 `hermes-oc-worker`，装载后应逐文件与宿主同值。

**装载即拦（本批新增的 M6 前置，取证于 13:15 只读查库）**：生产库 `model_products` 有 1 行已启用并以 `all_tenants` 发布（`7688fa34-82b9-44b2-9a73-bf3b3caf91d6`，provider `amd-tokenfactory`，型号名 `GLM-5.3-Flash`，两枚单价为空），`agents` 表内用同一（厂商，型号）配对的行有 **4 条**（Stack Agent、Cancel Agent 两条、Coding Agent）。闸门先按 `product_for_call` 命中该产品、再必读订阅行，于是两种装载形态各有后果＝① 只装代码不升库（`marketplace_subscriptions` 不存在）→ 判定读表失败，表现为 500 而不是 403；② 升到 016 但无通过态订阅行→这 4 条 Agent 的调用一律 403。放行条件二选一＝升库后先建一条通过态订阅，或置 `MARKETPLACE_GATE_ENABLED=false`。该前置属 §6 的 M6 行射程，本批不执行，登记在此供装载批次取用。

### 17.7 未执行与遗留（四类）

- **待 Owner 点名的后续阶段事项**：生产库升 `20261219_015`＋`20261219_016`、现役 api／worker 合并重建装载、现役真机的「上限调 0 全拦→删行全通」两条读数（三者同属 §6 的 M6 行）；一次版本库提交（§4 永久禁止未经点名执行，本批 0 次）。业主 12-19 两句定档＝「我不做任何操作」＋「自己处理完」，故上述四项本批确定不执行，后续各轮不得重列成疏漏。
- **与需求行的偏差（登记，不改需求）**：
  1. §4.5 第 135 行写「窗口内聚合值＋本次预估」与上限比较；实现只用已落账聚合值、判据为 `读数 >= 上限`，不做预估——依据＝A-3 与 §4.5 第 133 行「不做估算」。后果＝同一窗口内可能有一通调用把读数顶过上限之后，下一通才被拒。
  2. §4.3 第 119 行只声明配额接口的 `PUT`；本轮另建 `GET`（清单）与 `DELETE`（撤销）两向，理由＝没有清单与撤销时，「清空策略表即恒放行」只能走库操作而不是接口。
  3. §6 的 M4 回滚格（清空策略表即恒放行）本轮在替身库与用例层验证；现役镜像无配额路由，该形状在改动前无法用接口构造（三条请求 404，见 §17.6），与 §16.7 第 3 项同族，登记为写法与现实的偏差，是否改写 §6 属规范变更、须业主确认。
  4. 降级换厂商后的落账归属：`app/usage.py` 按应答厂商反查产品行，若应答厂商无对应产品则 `product_id` 与金额为空——金额窗因此低读，拒绝文案用「忽略了 N 行无金额」把低读幅度显式写出（K10 打红可证该提示不是摆设）。
  5. `POST /v1/tasks` 对同步即完成的任务仍答 202（`app/routes/tasks.py:391` 的路由声明，既有行为，本批未改，登记备查）。
- **独立问题**：§16.2 那 6 条既存 `alembic check` 漂移读数在 016 上仍是同样 6 条（三把尺归因见 §17.2），与本批无关、另次处理；§4.3 第 116 行 `GET /v1/marketplace/usage` 与第 119 行 `GET /v1/admin/marketplace/usage-overview` 两格在 §6 无批次行认领，M4 未建，归属待裁；`quota_policies` 只有（租户，产品，周期）粒度，租户级或全局默认上限没有设计，若要须另批改表与接口。
- **尚未验证**：`quota_policies` 与闸门在现役真机的实际读数（本轮只在替身库与隔离库验证）；`MARKETPLACE_GATE_ENABLED` 置假在现役镜像的实际生效路径（该键无编排件透传）；真实厂商调用命中配额时的端到端拒绝（本批真实厂商请求 0 次）；M5 看板与 `usage_events` 聚合的一致性（M5 未开工）。

### 17.8 副作用与回滚

- 生产库＝0 次写入（首尾同一读数：head `20261219_014`、11 张表、表名有序串 md5 `583d7f52c1c1484c3e220484d96eb3af`、`tenants=12`／`model_products=1`）；容器＝0 次重建／0 次重启；端口与编排件＝0 处改动；真实厂商请求＝0 次；版本库写入＝0 次；隔离库 `probe_m4`／`probe_m4b` 建完即删（收尾复测 0 枚）。
- 本机 SQLite 替身库 `test.db`（`.gitignore` 管住、由 `tests/conftest.py` 每轮删表重建）内新增配额替身行若干，无需清理。
- 取证落点＝`/tmp/redctl-m4/`（汇总件 `mutation.log`／`pg-probe.log`／`baseline.log`／`base2.log`；尺子 `drive.py`／`sub.py`／`probe_pg.sh`／`probe_seed.py`／`drift_probe.py`／`drift_cmp.py`；改动树副本 `tree/`＋`pristine/`，整个目录 6.1 MiB）。现役只读探针输出＝`/tmp/m4_live_probe.txt`（迁移目录、容器码差、库内读数）＋`/tmp/m4_live_bearer.txt`（路由与对照组）。本轮新增文件全部落 `/tmp` 与 `~/backups`，未写入版本库、未动他人备份。
- 本轮两处过程更正（记回落档，免得下轮重犯）：① 「pytest 挂住 30 分钟」的判读作废——那是我自己把输出接进管道造成的缓冲错觉，反证＝同一棵树单文件 3.28 秒、全套 25.31 秒各跑一次通过，此后调用形式固定为「重定向落盘再取退出码」；② `app/models.py` 曾出现两次不一致读数（366 行与 412 行）且文件修改时间有一次 ＋2 小时跳变，处置＝整份完整性扫（行数＋md5＋关键符号逐个点名），不覆盖、不回滚，现值以 §17.1 为准；③ 13:19:46 并行执行线把 `app/schemas.py` 里 `AgentModelProviderUpdate.model_tier` 的默认值改为可空（该文件相对 HEAD 的删除行由 0 变 1），本批未触碰该键，处置＝复测全套文件与用例（13:26＝`250 过／3 跳／0 红`）后按盘上现值登记，不覆盖也不回滚。
- 回滚次序＝删迁移 `20261219_016`（隔离库已验 `downgrade` 可重放）→ 摘 `app/routes/marketplace.py` 三面（:437／:474／:485）与 `_quota_entries`（:427）→ 撤 `app/marketplace.py` 的配额与判定层（:245～616 的新增段）→ 摘 `app/routes/tasks.py` 三处调用（:210／:314／:429）与 `_marketplace_gate`（:45）→ 撤 `app/usage.py` 的产品归属段（回到两列为空）→ 撤 `app/schemas.py` 两份出入参、`app/config.py` 与 `.env.example` 的开关 → 删 `tests/test_marketplace_quotas.py`。本文件 §17 与 §7／§9／§10 的改动由写前副本 `~/backups/m4-plan-doc/model-marketplace-plan.md.pre-m4-0444`（0444，只读）整份还原。

### 17.9 收尾状态定格

- **定格状态**：M4＝**代码就绪、现役未装载**。§9 的 M4 行三格各写「部分是」，不因替身侧 19 个节点全过＋15 项变异全打红而改判「已可达并验证」；§6 的 M4 通过判据里「未超限不受影响」在替身侧成立、真机 0 次。
- **我自行办尽的收尾**：本节登记；§7 五行补本批读数（迁移／测试／装载／真实厂商／版本库）；§9 第 209 行按 M4／M5 拆成两行；§10 四类各补本批事项；§6 的 M4 行三格（判据／反证／回滚）逐条对账结果见本节引言与 §17.4／§17.5。临时件按 M3 口径保留汇总件与原始日志，改动树副本 6.1 MiB 不删（根分区复测 432G 总／387G 用／23G 可用＝95%，体积不构成清理理由）。
- **不在我自行处理范围内**：版本库写入、生产库迁移、现役容器重建、真实厂商请求——四项保持 0 次。这不是未完成，而是 §4 永久禁止事项与生产口径本就要求点名；本节把它写成终态而非待办催办。
- **回滚入口**：§17.8 的写前副本还原本轮全部文档改动；代码改动的还原依据＝§17.1 逐文件的行数／md5 前 12 与 §17.6 的现役对照表（HEAD 仍是 `85ce44b`＝M2 那次提交，本批 0 份入库）。

## 18 M4 闭口轮执行记录（业主 Close 表八行点名）

12-19 14:0x 业主给出 8 行 Close 表（P0 生产数据兼容／P1 生产库迁移／P1 现役装载／P1 配额真实业务验证／P1 并发与窗口边界／P1 用量落账／P1 失败与降级场景／P2 版本库同步）并令「解决上述问题」。该点名同时授权本批四项生产口径动作：生产库升 015＋016、现役 api／worker 合并重建装载、真实厂商最小流量请求、一次本地版本库提交。远端推送未点名＝0 次。本节由我落档；取证落点＝`/tmp/m4-close/`（探针件 5 份＋逐条读数 `live.jsonl`＋`p0.log`／`prod_state.log`／`prod_schema.log`／`mig_probe.out`／`build.log`／`pytest_*.txt`），本文件写前副本＝`~/backups/m4-close-doc/model-marketplace-plan.md.pre-m4close-0444`（只读位）。§17 的历史陈述按只增不改保留，本节只补闭口轮现值并在 §18.11 给出三态改判。

### 18.1 P0 生产数据兼容＝通过

- 装载前先读闸门判定，不猜：在容器内对全部非沙箱租户的 13 条 Agent 逐条调 `evaluate_call_gate`（只读）——9 条的厂商／型号组合没有在册产品行，判定为「无目录覆盖，放行」；4 条（4 个租户各 1 条启用 Agent：`9cfdc523`／`cbdc13c9`／`db924744`／`4355ebbe`）落在唯一在册产品 `7688fa34-…`（厂商 `amd-tokenfactory`、型号 `GLM-5.3-Flash`、发布面向 `all_tenants`）上。
- 这 4 条放行判定的前提是订阅行存在。自助申请路径打不通：租户密钥以散列值入库（`app/security.py` 的 `api_key_hash`），仓内没有明文可签，四条申请实测全 HTTP 401（未授权状态码，`p0.log` 第 1 步）。因此回填走带标记的直接写入，`decided_by='admin:m4-close-backfill'`，与接口写的 `admin:<密钥指纹>` 形状不同名、事后可辨（`p0_backfill.py`，先干跑再 `--apply`）。
- 终读：`marketplace_subscriptions` 6 行全 `approved`（4 条回填＋2 条沙箱自申请→管理员批准），0 条 pending／0 条 rejected；装载后现役三入口对存量流量 0 条 500、0 条因存量数据形状产生的 403（真机读数见 §18.4）。
- 闸门判定不写库这点用两条独立尺复核（§18.6 末格）：跑完整套只读判定前后，三张表计数逐枚相等。

### 18.2 P1 生产库迁移＝通过（结构与预期一致）

- 生产库版本现值 `20261219_016`，13 张表；两份镜像内的迁移目录含 014／015／016 三份。
- 声明↔实存对账件＝`mig_probe.py`（喂给 `hermes-oc-api-1` 内解释器执行，输出 `mig_probe.out`）：`marketplace_subscriptions` 与 `quota_policies` 的列名／类型／可空／长度、CHECK 取值约束集合（建表时写的合法值规则）、唯一约束列集、外键指向与级联动作、索引名集合逐项相等，缺席 0、多余 0；两条 CHECK 的约束原文一并落档。
- 约束真打 7 条，各自在保存点内插入后回滚：周期取 `week` 拒、`max_requests=-1` 拒、`max_requests=0` 收（0 是真上限不是空值）、(租户, 产品, 周期) 重复拒、`approved` 缺裁决人拒、产品不存在触发外键拒、订阅 (租户, 产品) 重复拒——7/7 命中预期，回滚后两张表计数与探针前逐枚相等，零残留。
- 尺子能判红：故意写错可空性与唯一约束列数两项，对账件都报不一致并打出 `RULER CAN GO RED`，否则上面的相等只是空转。第一轮把方言渲染出的带引号类型名（形如 `'VARCHAR(36)'`）与 `timestamp` 简写当差异，误报 8 处不符，已改为归一化后比较并复测。

### 18.3 P1 现役装载＝通过（代码与镜像一致、闸门在册）

- 14:24:46 重建 api／worker，镜像 api `24dae99b9786`／worker `129f86968566`（`build.log` 尾部两行镜像摘要逐字对得上）。固定口径照旧：项目名 `hermes-oc`＋`docker-compose.yml`＋`deploy/docker-compose.agent2.example.yml` 两份同带＋仓外环境文件 `~/.hermes-oc/deploy.env`＋清华镜像源构建参数；未用 `--remove-orphans`。
- 拓扑复测：api／worker 同时挂 `hermes-oc_default`／`hermes-oc_opencode_agent_2`／`hermes-oc_opencode_agent_default` 三张网，双运行时可达性未因重建丢失。
- 代码一致性：`app/` 顶层 21 份 `.py` 的校验摘要（md5 摘要值）集合，接口容器（api）与后台执行容器（worker）内均与宿主排序后逐枚同值。首轮聚合摘要不等是 `find` 输出次序差、不是内容差，按只增不改登记为读数过程。
- 开关在册：两容器 `MARKETPLACE_GATE_ENABLED=true`，值来自仓外环境文件第 48 行；编排件已补透传（`docker-compose.yml:86`／`:144`，默认仍 `false`）与 `.env.example:82` 示例行——§10 里「该键无编排件透传」这条已闭合。
- 两容器时区变量均未设，容器内时钟即协调世界时，影响见 §18.5 的偏差登记。

### 18.4 P1 配额真实业务验证＝通过（现役真机三态齐）

全部打在 18801 现役接口上、以沙箱租户实测，`live.jsonl` 逐条可回放：

- 未订阅拒绝：产品在册且发布给全体、租户无订阅行 → 异步入口 HTTP 403，文案点名产品 id／显示名／厂商／型号／租户 id 与「无订阅行」；该次 `usage_events` 0 行新增、`tasks` 0 行新增（拒绝既不建任务也不落账，更未拨厂商）。
- 第二个入口同形状：同步流式入口（`POST /v1/tasks/stream`）两个租户各测一次 → HTTP 403 且响应体不是事件流（无事件名行），判定发生在拨号之前。第三个入口（同步模式，`mode=sync`）本轮未打真机，19 次提交全为异步——登记为未执行，见 §18.10。
- 有效订阅放行：同一租户自助申请→管理员批准（裁决人形如 `admin:b189522e668f`）→同一 Agent 同一提示词 → HTTP 202 → 终态 `succeeded`，落账 1 行（金额见 §18.6）。
- 上限调 0 必须全拦、调回必须全通：建 `max_requests=0` 的策略行后同一路径被拒；`DELETE` 撤行（HTTP 204）后恢复 202。两档不同值，判据不是恒真尺。撤一条不存在的策略时 HTTP 404 且文案点名是哪个租户／产品／周期没有行。
- 429 文案要求（点名上限与当前读数）实测形状：`quota exceeded: quota_policies row '3e2dfdc7-…' caps max_requests at 2 request(s) for product …`，同句给窗口区间 `2026-12-19 00:00 to 2026-12-20 00:00 UTC+00:00` 与「已持有 N 次调用」。
- 出参形状事实（登记，不作缺陷）：配额接口只回策略行与产品标签，「窗口内已用量」读数不在清单出参里，只在拒绝文案里出现；本轮三次写入回显中该四项为空是接口本身不提供，而非闸门算不出——闸门算得出的证据就是上一条 429 文案。§4.3 那两格用量接口（租户侧用量与管理侧总览）在 §6 无批次认领，归属仍待裁。

### 18.5 P1 并发与窗口边界＝通过（含承重反证），一处偏差

- 现役并发：上限 2 的沙箱租户同刻发 6 条 → 状态码分布 `202×1 ＋ 429×5`，无超发。
- 现役那一条不足以证行锁承重（判定路径里的排他行锁语句 `FOR UPDATE`——读该行并锁住到事务结束——在 SQLite 替身库（本机文件型测试库）被忽略），因此补一把隔离 Postgres（本机另起的一次性独立数据库）尺：一次性库 `hermes_race`（本机 15499，跑完即删，不触厂商、不触生产库）同种子跑两变体——甲＝原样，6 线程过同一个入队函数 → 放行 2、拒 4，恰等于上限；乙＝把 `with_for_update` 换成恒等返回（锁摘掉）跑同一棵树 → 放行 5、拒 1，明显超发。乙必须超发，甲的相等才有意义（`race_probe.py`，判据行 `overall: PASS`、退出码 0）。⇒ 入队处那把行锁是承重的。
- 窗口边界：同一批账行在自然日窗读 2、在自然月窗读 3——早于当日 00:00 两天的那条合成行只被月窗计入；该行按 id 删除并复测不存在。文案里的窗口区间随周期切换、跨年与跨月边界值随窗口标签一并给出。窗口边界在本探针件内独立重算（不复用 `window_bounds` 的结果当期望值），否则相等是自证。
- 过程更正（只增不改）：`live_m4b.py` 的窗口段用「文案是否含 `3 booked`」当判据是错措辞，真文案写的是「已持有 N 次调用」，那两枚布尔字段因此恒无意义；原始文案已逐字落 `live.jsonl`，读数按文案采信，两枚布尔字段作废。
- 偏差登记（本批不改代码）：容器未设时区 ⇒ 自然日与自然月按协调世界时切，与运维口径的 +08:00 日界差 8 小时。解法＝编排件为 api／worker 设时区变量；这会改变既有账行的窗口归属，属部署口径变更，另次点名再动。15:1x 业主裁定按该解法处置，落地与取证见 §19.2／§19.5。

### 18.6 P1 用量落账＝通过（含单价冻结）

- 本轮真实厂商成功落账 9 行（库内 `usage_events` 本轮新增行数为准），9/9 为厂商上报用量，输入 token 恒 26、输出 17～82；`attempt_count` 7 行为 1、2 行为 2（降级那两行）。探针件里另有终态读数 `succeeded` 8 条＋`failed` 5 条，与库内 9 行的差值来自两个阶段脚本对同一轮的分别记录，以库内为准。
- 独立复算：把在册产品临时定价（输入 1000／输出 200 每百万 token），落账行 `input_tokens=26`／`output_tokens=30`，本件内独立实现的上取整公式算得 1，与库中 `cost_minor_units=1` 相等；期望值不由被测函数计算得出。
- 冻结验证：落账后把该产品单价清回空值（与改价前逐字段位级相等，含币种与计价单位），已落账那行金额仍为 1——不随目录价回滚而改写。
- 未定价产品的行金额为空值而非 0＝「未知不等于免费」在真机成立（本轮另 8 行均为空金额，因产品未定价）。
- 归属：`provider_name`／`model_ref` 记应答侧（`amd-tokenfactory`／`GLM-5.3-Flash`），`product_id` 反查命中唯一在册产品行。
- 只读双尺：整轮闸门判定前后，`marketplace_subscriptions`／`quota_policies`／`usage_events` 三表计数逐枚相等；终读 `quota_policies` 0 行（本轮建过的策略全部撤净）。

### 18.7 P1 失败与降级场景＝通过，一处落账口径偏差

- 失败不扣额：给不可达厂商建产品＋发布给单租户＋绑定 Agent，上限设 1 → 首轮 202→`failed`（错误点名「该厂商没有 API Token」），落账 0 行、未结束任务行 0；紧接第二次仍放行，失败不消耗窗口读数。
- 降级链路：给该厂商补一枚假 Token 后，主选在拨号阶段失败、链路转向 `amd-tokenfactory` 并成功 → 终态 `succeeded`，落账恰好 1 行且 `attempt_count=2`——两次尝试只记一次量，无重复计量、无重复扣额。
- 删除守卫次序（实测事实）：厂商仍被 Agent 选为默认时，删除该厂商返回 409 并点名「仍被 1 个 Agent 选择」；先删 Agent 再删厂商得 204。本轮探针件按此序撤净，终读厂商 6 行、产品 1 行、发布 1 行、策略 0 行。
- 落账归属偏差（登记，本批不改）：降级成功那行记在应答厂商的产品上，于是（a）请求产品上的配额不被降级流量扣减，（b）租户未订阅的目标产品可经降级被触达。判定依据＝M4 需求行只声明「入队处拦截」，按应答厂商反查是 `app/usage.py` 的既有口径；是否改成按请求产品扣额属供应商层设计，另次裁定。真机样本＝沙箱 t3 那 2 行 `attempt_count=2`。15:1x 业主裁定＝改，按请求产品扣额；落法与未覆盖的第二半见 §19.1／§19.6。

### 18.8 P2 版本库同步＝通过（一次本地提交，推送 0 次）

- 提交 `0046f4c`「Gate listed products on subscriptions and quota windows at admission」＝14 份文件、2417 增／24 删：`.env.example`、`app/config.py`、`app/main.py`、`app/marketplace.py`、`app/models.py`、`app/routes/marketplace.py`、`app/routes/tasks.py`、`app/schemas.py`、`app/usage.py`、`docker-compose.yml`、迁移 `20261219_015`／`20261219_016`、`tests/test_marketplace_quotas.py`、`tests/test_marketplace_subscriptions.py`。
- 提交前全套实测：`254 过／3 跳／0 红`、25.42 秒、退出码 0（`pytest_commit_pre.txt`）。较 §17 的 250 多出的 4 个节点是闭口轮补的用例。
- 提交内容＝工作树：对上述 14 份路径跑工作树差异与暂存区差异，均为 0 行（本轮实测）。
- 排除清单：`README.md`、`.github/workflows/image.yml`、`deploy/nginx-web.conf`、`site-progress/` 四份、`app/routes/agents.py`、`docs/opencode-integration-checklist.md`、`docs/phase-b-plan.md` 属并行执行线的工作树改动，未并入本提交；本文件与本机 SQLite 替身库分别被忽略规则 `docs/*`／`*.db` 挡住，按「忽略件一律不入库」未提交、未用强制添加绕过。
- 远端：本地领先 `origin/hermes-opencode` 4 个提交；推送未点名＝0 次。

### 18.9 副作用与残留

- 生产库保留的取证载体：3 个沙箱租户（名以 `M4 close sandbox` 起头）与 3 条同名 Agent、本轮 9 行账行、6 行订阅。探针件一律按名过滤排除，不当业务数据复用。策略行、坏厂商、坏产品、坏发布已撤净。
- 一次性资源：隔离库 `hermes_race` 与配套临时容器跑完即删；本目录取证件（含逐条读数）按 M3 口径保留，不删。
- 凭证纪律：本轮未改任何凭证文件；管理员密钥与库口令只在进程内取用、未打印；沙箱租户密钥写入 0600 权限文件 `sandbox_keys.json`，`live.jsonl` 内 0 处出现密钥值。
- 本轮两处过程更正（我造成，记回落档）：① 第一次文档改动把「锚点＋补句」写成了「补句替换锚点」，§7／§9／§10 十格的原句被吞掉——处置＝用写前 0444 副本整份还原（还原后摘要与还原前逐位相同 `7327a9…`），改成「前缀＋插入＋后缀」三段式重做，并把验收尺换成「与写前副本做字符级差异，只允许 insert 操作」，实测 11 段插入、0 处删除／替换，十格竖线数不变；② 本节①号位之外的第二条更正自我打回：初稿在此另列一条「§9 补句曾把成功落账写成 13 次」，落档后自查——本轮任何一次读数里都没有出现过该数字，那是我自己造出来的一条不存在的失误记录，已删除。留下的事实只有一条：本轮成功落账以库内新增 9 行为准，§9 补句写「累计 12 次（本轮 9 次）」＝此前 3 次＋本轮 9 次，两处口径同一轮实测对撞过。登记此条是为了说明「写过程更正之前也要核证据」这条要求对我自己同样生效。
- 回滚入口：本文件 §7／§9／§10 的补句与本节由写前副本整份还原；代码侧回滚次序仍见 §17.8，且自 `0046f4c` 起多一步＝版本库需新提交反向撤销（版本库写入需另次点名）。

### 18.10 三档现值（按 18:0x 起的强制分档口径）

- 已落地配置＝迁移 015／016 已在生产库；现役 api／worker 已装载本批代码（镜像 `24dae99b9786`／`129f86968566`）；闸门开关经环境文件为真且编排件已透传（默认关）；目录侧在册产品 1 条＋发布 1 条＋订阅 6 条全通过；策略表 0 行＝恒放行状态，可按 (租户, 产品, 周期) 随时收口。
- 未验证的厂商接线＝`Messages` 协议线（即厂商的第二种对话接口协议）走配额闸门的路径；按能力声明拒绝高档位的形状；成本窗口与 Token 窗口的真机读数（本轮只测请求数窗口）；租户级或全局默认上限（表粒度只有 (租户, 产品, 周期)）；同步模式入口的真机闸门读数。
- 未执行的真实请求＝远端推送；把流式入口打到成功首帧（拒绝腿已在真机命中，成功腿需要一台空闲运行时，本轮无）；把闸门开关置假后的现役放行对照（本批未在生产关闸试验）。

### 18.11 §9 三态改判与遗留事项归位

- M3 行（订阅申请与审批）：代码就绪＝是（已进版本库 `0046f4c`）；未启用＝否（生产库已升 015、现役已装载）；已可达并验证＝是（替身侧三条路径＋真机「自申请→批准→放行」一条读数齐）。
- M4 行（配额策略与入队拦截）：代码就绪＝是（已进版本库 `0046f4c`）；未启用＝否（生产库已升 016、现役已装载、开关为真）；已可达并验证＝部分是——Close 表七行判据在真机均有读数，但成本／Token 窗口、`Messages` 协议线、同步入口成功腿、关闸对照四格仍 0 次，因此整行不升「是」。
- 遗留事项四类归位（相对 §10 的增补）：
  - 暂不实施＝把降级流量的扣额改到请求产品上（属供应商层设计，待另次裁定，见 §18.7）；给 api／worker 设时区变量（会改既有账行窗口归属，待另次点名，见 §18.5）。
  - 独立问题＝配额清单出参不回「窗口内已用量」读数，是否补进 §4.3 两格用量接口；`quota_policies` 无租户级／全局默认粒度；§16.2 那 6 条既存 `alembic check` 漂移读数与本批无关，仍在原处处理。
  - 后续阶段事项＝M5 看板与 `usage_events` 聚合的一致性；§4.3 第 116／119 两格用量接口的批次认领；广场页面侧「申请」按钮与管理员审批界面（含配额管理区）仍无批次行认领。
  - 尚未验证＝§18.10 第二、三档所列全部条目；另加一条＝现役并发 6 发那一格只覆盖异步入口，与隔离库那把尺的结论是否同源，未在真机对锁本身做变异反证（真机侧不能摘锁，属不可构造对照）。

## 19 两处偏差处置轮（业主 12-19 15:1x 裁定＝编排件设 `TZ`、降级改成按请求产品扣额）

裁定原文＝「那两处偏差按你的判断处理：编排件设 TZ，降级改成按请求产品扣额」，指 §18.5 末的时区偏差与 §18.7 末的落账归属偏差。本批只落代码与取证，未做生产库升级、未做现役重建、未跑仓内测试（理由见 §19.7）。

### 19.1 我对「按请求产品扣额」的解读与取舍

一句「扣额」可以有两种落法，我按下面这种做，并把另一种显式否掉：

- 采纳＝账行**新增一枚「扣额产品」标识** `charged_product_id`，存「入队闸门当时判定的那个产品」；配额窗口按它分组，`product_id`（应答厂商反查出的产品）继续决定成本与厂商对账。于是降级流量扣的是租户申请的那个上限，而账单金额仍等于实际应答厂商的单价——真实成本不会被请求产品的标价改写。
- 否掉＝把 `product_id` 直接改写成请求产品、或另建第二张计量表。前者会让账行失去「谁应答的」这一层，厂商账单无法复核，且与 §18.6 已证的「单价按应答产品冻结」冲突；后者违反 `usage_events` 作为唯一计量源的设计约束（§3）。
- 历史账行不回改：闸门没判定过产品的行（开关关着、或请求本身未上架）`charged_product_id` 为空值，窗口读数按 `coalesce(扣额产品, 应答产品)` 回落到旧口径，因此既有账行在两种改法下的读数与本轮之前完全一致，不需要数据迁移。

### 19.2 落码面（7 份路径＝6 份既有文件 ＋ 1 份新建迁移，全在工作树，0 份进版本库）

- `app/models.py`：`UsageEvent` 加 `charged_product_id`（可空字符串列，与 `product_id` 同样不带外键约束——账行是只追加的，产品行日后可删）；类文档串补「扣额产品」与「应答产品」分工。
- `migrations/versions/20261219_017_usage_charged_product.py`（新建）：加列，`down_revision = 20261219_016`。
- `app/marketplace.py`：`usage_in_window` 的分组谓词改为 `coalesce(UsageEvent.charged_product_id, UsageEvent.product_id) == product.id`，注释写明「降级换了厂商，但上限是照请求产品判的」；文档串补一句「按扣额产品分组，因此降级不会去花租户从未申请过的上限」。
- `app/usage.py`：`record_call_usage` 新增关键字参数 `charged_product_id`（非字符串或空值一律落空值，避免超长值把整行写入挤进异常分支而丢账）；`record_usage_event` 自己从 `task.config_snapshot` 取入队时判定的产品号，所以异步工作端不需要改调用点。
- `app/routes/tasks.py`：流式入口原先丢弃了闸门结论，现接成 `chat_verdict` 并把判定到的产品号传给落账；异步入口的产品号本来就已烙在任务快照里（§17.4），两处入队点共用同一条归属。
- `docker-compose.yml`：api 与 worker 两个服务的 `environment` 各加 `TZ: ${TZ:-Asia/Shanghai}`；`.env.example` 加同名键与两行说明（自然日／自然月按此时区切界，账行本身仍按 UTC 存储）。

### 19.3 隔离库取证（一次性库，跑完即删，0 次厂商流量、0 次生产库写入）

载体＝本机临时起的一次性 Postgres（独立数据库，端口 15499，跑完 `docker rm -f` 已删），先 `alembic upgrade head` 走到 `20261219_017` 再灌种子数据。探针件＝`/tmp/m5-round/probe.py`，原始读数 `/tmp/m5-round/normal.log`。场景＝请求产品「贵」（输入／输出各 999999 每百万 token）且唯一带上限（自然日 1 次），应答产品「便宜」（1000／200）且**没有已批准订阅**，一次调用主选失败后由应答厂商成功应答。

九条判据全过（正常态）：

1. 基线：请求产品窗口 0、闸门放行（`within_quota`）。
2. 账行两枚归属并存＝`product_id=m5-product-ans`／`charged_product_id=m5-product-req`。
3. 降级扣在**请求产品**上（该窗 `requests=1`）。
4. 应答产品窗口不被扣减（`requests=0`）——§18.7 偏差 (a) 的直接反证。
5. 成本仍按应答厂商单价（`cost_minor_units=1`；若按请求产品价应为 200）——证明 19.1 的「扣额与成本分家」不是口号。
6. 第二次调用请求同一产品被自己的上限拒（429 文案点名策略行号与上限）。
7. 直接调用那个未订阅的应答产品仍得 403（入口闸门在册）。
8. 无归属的历史形状行（`charged` 为空）仍计入应答产品窗口＝旧口径不变。
9. 时区：同一时刻 `window_bounds("day")` 在 `TZ=UTC` 下起点为 `2026-12-19 00:00`、在 `TZ=Asia/Shanghai` 下起点为 `2026-12-18 16:00`（UTC 表示），窗口标签分别显示 `UTC+00:00`／`UTC+08:00`＝仅时区变量即把自然日界挪 8 小时，代码无需改。

反证两组，各自打红，证尺非恒绿（变异操作在探针进程内改谓词／改写入，不改盘上文件）：

- 甲＝把窗口谓词退回「只按应答产品分组」（＝改动前行为）：红 4 条＝第 3、4、6、8 条判据（请求窗读 0、应答窗读 1、上限不再拒、历史行归属改变）。⇒ 新谓词承重。
- 乙＝让写入端丢掉 `charged_product_id`（＝记账不改）：红 5 条＝第 2、3、4、6、8 条判据。⇒ 落账段承重，且甲乙各打红不同的格子说明两半都需要。
- 甲的读数里第 5、7、9 条仍过＝成本与入口闸门不受归属改动影响，这是预期的不变量，不当反证缺口。

### 19.4 迁移往返与回滚代价（实测）

`20261219_016 → 017` 加列成功；`017 → 016` 回滚把列删除且**既有账行保留、已写入的扣额归属值随列丢失**（往返后重查得 `ledger_rows=2 / attributed_rows=0`）；再次 `upgrade head` 列恢复为空值。⇒ 回滚不是无损操作：若生产库升过 017 后已有账行带归属，回滚会把那部分判定结果抹平，窗口读数退回应答厂商口径。此事实登记备查，不因此改用「不建列」的方案（见 19.1 已否掉的两条）。

### 19.5 `TZ` 的生效链与已证边界

- 已证＝现役镜像内含时区库（容器内 `/usr/share/zoneinfo/Asia/Shanghai` 存在，`zoneinfo` 可加载），同一镜像加 `-e TZ=Asia/Shanghai` 后 Python 报 `CST` 且本地时刻比容器内现状早 8 小时；`docker compose config` 渲染后 api 与 worker 两项均带 `TZ: Asia/Shanghai`（编排件层，未启动容器）。
- 未证＝现役两容器此刻仍未生效（宿主 15:27 复测＝容器内 `TZ` 读为空、时区名报 `UTC`、容器本地钟读 `07:27`，比宿主少 8 小时；同一镜像的一次性容器加 `-e TZ=Asia/Shanghai` 在同一时刻读 `15:27` 且时区名 `CST`），必须经一次重建或重起才生效；本批未动现役。
- 口径变更后果（如实写）：`TZ` 生效后，**既有账行的窗口归属会重划**——账行时间戳不变，但自然日／自然月的切界点挪 8 小时，跨界的旧行会换窗。本轮隔离库里没做「重划前后同一批行读数差多少」的真机测量，登记为未验证。
- 没做的配套＝`web`（Nginx 静态与反代容器）未设 `TZ`，其访问日志时间戳仍走容器默认；Postgres 的 `CURRENT_TIMESTAMP` 默认值不受影响。业主裁定只指配额窗口，我不扩面。

### 19.6 本裁未闭合的一格（显式登记，不当已解决）

§18.7 那条偏差有两半：(a) 请求产品不被降级流量扣减——本裁已修并有读数；(b) 租户未订阅的产品可经降级被触达——本裁**没修**，因为降级链的候选选取（`app/providers.py` 的候选序列）从不查订阅表，要让「未订阅的产品不能被当作备胎」成立得改供应商选取规则，属业主先前划给「供应商层」的设计变更，不在「按请求产品扣额」这句话的射程内。探针第 7 条恰好量到这一格的现状：同一产品在「直接调用」时被 403 拦住，在「作为降级应答方」时却把账记进了本次调用。是否要拦，待另次裁定。

### 19.7 状态与待点名

三档现值＝**已落地配置**：工作树 7 份路径（6 份既有文件 ＋ 1 份新建迁移），编排件两份服务的环境段各加一枚 `TZ`；**未验证的厂商接线**：本批 0 次厂商请求；**未执行的真实请求**：现役容器仍跑改动前镜像，生产库 head 仍 `20261219_016`，无 017。

| 待点名项 | 前置 | 说明 |
| --- | --- | --- |
| 生产库升 `20261219_017` | 业主点名 | 加列可空、无外键，对既有行与既有接口零影响；回滚代价见 §19.4 |
| api／worker 合并重建装载 | 与上一项同批最省 | 固定口径＝项目名 `hermes-oc` ＋ **三份 `-f` 同带**（`docker-compose.yml`＋`deploy/docker-compose.agent2.example.yml`＋`deploy/docker-compose.web.yml`，该件头注写明三份同带）＋ `~/.hermes-oc/deploy.env` ＋ 清华 `--build-arg PIP_INDEX_URL`，并沿用本栈既有口径＝永不带 `--remove-orphans`；装载后需读 `TZ` 与账行归属各一次 |
| 仓内测试编写与执行 | 业主点名（规则要求逐次授权） | 静态核对结论＝存量用例不受影响：`tests/test_marketplace_quotas.py:229` 的账行构造只用关键字且不填新列，落空值即回落到旧谓词读数，故本轮 0 行测试改动；若要补「降级扣请求产品」这条新契约的仓内用例，需点名后编写 |
| 已定价产品的真机读数、`Messages` 协议线、成本与 Token 两种窗口、同步入口、关闸对照 | 沿用 §18 登记 | 不因本批变化 |

> 15:2x 同轮自校正＝§19.2 标题与 §19.7 首句原写「6 份文件」，那是 §19.2 的分条数；本轮实际改动路径经 `git status --porcelain` 实测为 **7 份**＝6 份既有文件（`app/models.py`／`app/marketplace.py`／`app/usage.py`／`app/routes/tasks.py`／`docker-compose.yml`／`.env.example`）＋ 1 份新建迁移（`migrations/versions/20261219_017_usage_charged_product.py`），两处数字已就地更正；§19.5 那条未证项的复测时刻改写为 15:27 那组现役容器读数（现役 `TZ` 空／报 UTC／容器本地钟 07:27，同镜像加变量的对照容器读 15:27 报 CST）。
> 15:3x 同轮二次自校正＝§19.7 表内「api／worker 合并重建装载」那格原写「两份 `-f`」，与仓内既定口径不符：`deploy/docker-compose.web.yml` 头注（业主 12-19 08:2x 裁定 B 通道时写）明确固定调用＝三份编排件同带，本轮已按三份改写。同时如实登记一个现况差＝现役 api 容器的标签 `com.docker.compose.project.config_files` 只列前两份（14:2x 那次闭口轮重建按两份跑），`web` 容器由 09:2x 另一次单独起、至今在跑；阶段B 台账里那条「少带一份编排件 ⇒ api／worker 掉网络、解析不到第二个运行时主机」的教训同向适用（该次是两份里少了一份 agent2），因此该格按「三份同带」执行，不再沿用两份的写法。


## 20 计量一致性补查轮（业主 12-19 15:5x 点名执行顺序第 1、2 项＝只读补查三项 ＋ 补仓内契约测试）

本轮只做业主边界内的事：只读取证 ＋ 写测试 ＋ 跑测试。产品代码 0 行改动、生产配置 0 处改动、生产库 0 次迁移、容器 0 次重建、版本库写入 0 次、真实厂商请求 0 次。业主表第 4／5／6 项（生产迁移、合并重建、生产验收）按裁定继续搁置，本轮不动。

### 20.1 并发扣额（只读结论）

- 普通任务入口受租户行锁保护。调用链＝`app/routes/tasks.py:463` → `_admit_task_call`（定义 `app/routes/tasks.py:66`，锁行在 `:74` 的 `with_for_update()`）→ `_marketplace_gate` → 同事务插入任务行 → 提交在 `app/routes/tasks.py:497`。锁把「读窗口」与「写下这条在途调用」压成一段原子操作，第二个并发提交判定时，窗口里已经含上第一个调用，所以这条链上的扣额上限不会被并发穿过。
- 窗口两个分量＝已落账行 `app/marketplace.py:364` 的 `usage_in_window`（按 `charged` 表达式分组，`:387` 定义、`:397` 用作谓词）＋在途行 `app/marketplace.py:341` 的 `open_calls_in_window`（按 `config_snapshot` 里的裁决产品标识匹配）。
- **偏差 F-1＝流式入口没走同一把锁。** `app/routes/tasks.py:328` 直接调 `_marketplace_gate`，既不调 `_admit_task_call`、也不写任务行（落账时 `task_id=None`，见 `app/routes/tasks.py:396-407`）。在途计数的数据来源是任务行，流式调用根本不产生任务行，因此并发 N 路流式读到的窗口值完全相同、N 路全部放行，扣额上限可被超出 N-1 次；落账又发生在流结束之后（同一处 `:396`），所以「先扣后放」在流式路径上不成立。
- F-1 的反例（形状，未真机执行）＝给某租户在某产品上设 `max_requests=1`，同时发两路 `POST /v1/tasks/stream`，两路都返回 200 且窗口留下 2 行。本轮**未执行**：`tests/conftest.py` 用的替身库（SQLite，一种单文件数据库）会忽略 `FOR UPDATE`，行锁语义测不出来，判红必须落在真库＋多线程；业主复核表第 1 行「并发超扣」仍记 未执行。
- 流式客户端中断／取消时那一行是否落账，只读面上看是「生成器未走完就不会执行到 `:396`」，同样未真机执行。

### 20.2 异步重试（只读结论）

- 落账点全库只有两处＝任务路径 `app/execution.py:347`、流式路径 `app/routes/tasks.py:396`；重试环＝`app/worker.py:38`（`max_retries=max(0, settings.task_max_attempts - 1)`）配 `app/worker.py:123-141`（`except Exception` → `db.refresh(task)` → 仍有次数则 `raise self.retry(...)`，否则 `terminate` 记 failed）。`execute_task` 每次重来都会重新锁行（`app/execution.py:88`）、置 running 并提交（`:96`、`:99`）、再拨厂商、再落一行。
- 关键次序＝**落账与终态提交不在同一次提交里**。`record_usage_event` 的插入走保存点（savepoint，一种可单独回滚的子事务，`app/usage.py:87-88`），成功分支本身不 `commit`；提交在 `try/except/else` 结构的 `else` 段 `app/execution.py:461`。由此分三种形状：
  1. `else` 段抛异常（`save_conversation` 在 `app/execution.py:437`，`extract_long_term_memories` 在 `:450` 且只兜住 `ModelProviderError` 与 `ValueError`）——按 Python 语义，`else` 段的异常不被本 `try` 的 `except` 接住，直接穿到调用方；此时「已落账那一行」与 `task.status = "succeeded"` 都还悬在未提交状态。
  2. 上层 `app/worker.py:123` 接住后重试或 `terminate`（定义 `app/worker.py:46`，状态不同才 `db.commit()`）→ 那一行账跟着**失败态**一起落库：对外读作 failed、`result` 为空，账上却已经扣了一次；若随后真的重试，同一个 `task_id` 会留下第二行，因为 `usage_events.task_id` 的索引是 `unique=False`（`migrations/versions/20261219_013_usage_events.py:47`），表上没有「一个任务只落一行」的约束。
  3. 软超时（`app/execution.py:368`）在其 `except` 里 `db.commit()`（`:397`）后原样抛出，而 `app/worker.py:94-122` 对该异常只记 `timed_out` 并重试环外直接返回，所以是「一次超时扣一行」，与形状 2 不同源。
- 判定口径：按厂商实际拨号次数扣额本身说得通（重试确实又拨了一次厂商），所以「重试扣多行」不是缺陷；**待裁的是形状 2**——终态读作 failed 却已扣额、且没有任何去重键约束这一行。登记为 F-2，本轮不改产品代码。
- 业主复核表第 3 行「异步重试重复扣额」＝未执行。要判红需把 Agent 的 `memory_mode` 设为非 `none` 并让 `save_conversation` 抛一个不在兜底名单里的异常（同步模式即可复现形状 1→2 的提交次序），异步重试那一半还需要 Celery（一个后台任务队列）替身，本轮没搭。

### 20.3 配置快照不可变性（只读结论）

- 写入点两处＝`app/routes/tasks.py:240` 与 `app/routes/tasks.py:484`，键名 `ADMISSION_PRODUCT_KEY`（定义 `app/marketplace.py:337`，值 `marketplace_product_id`），取值来自闸门裁决 `app/marketplace.py:622`。
- 改写点 0 处。全仓 `config_snapshot` 命中 21 处（`grep -rn config_snapshot app/`）：读取面＝`app/execution.py:93/94/114/118/123/192/211/249/278/300/435`、`app/usage.py:168`、`app/routes/tasks.py:562/563`、`app/marketplace.py:351`（查询投影），除列定义 `app/models.py:346`、出参字段与校验器 `app/schemas.py:168/174`、注释 `app/marketplace.py:348` 外，逐条都是 `.get(...)` 读，没有一处赋值、`update`、`pop` 或切片改写；任务路由共五处（`app/routes/tasks.py:195/425/528/545/553`），`cancel` 只动 `status` 与 `completed_at`。⇒ 快照自插入后确实不变，业主提出的「快照生成时机与后续不可变性」这一格按只读面成立。
- 客户端伪造不了＝`TaskCreate`（`app/schemas.py:147`）不含 `config_snapshot` 字段，该键只能由服务端在裁决后写入。
- **偏差 F-3＝内部标识对外可见。** `TaskOut`（`app/schemas.py:160`）把 `config_snapshot` 原样回出（`:168`），其脱敏校验器（`:174`）只把 `model_api_key_encrypted` 换成布尔值；于是租户在任务详情里能看到平台内部的裁决产品标识。不泄密钥，但把内部主键给了对外契约，登记待裁。
- 已执行的反证＝本轮第 4 个新用例：在厂商调用进行中把被裁决产品下架（`model_products.enabled = false`），落账行的 `charged_product_id` 仍是裁决那一个；同一批数据里紧接着的一次调用因为不再被裁决，`charged_product_id` 为空。两个读数同时给出，才不至于把「快照带着走」误读成「闸门根本没看货架」。

### 20.4 时区与索引两条补记（业主表第 5 行的技术前置）

- `usage_events.created_at` 名义上有两个写入者：应用侧 Python 的 `utcnow()`（`app/models.py:313`，写入不带时区的协调世界时），以及迁移 013 的列默认值 `CURRENT_TIMESTAMP`（`migrations/versions/20261219_013_usage_events.py:32`）。PostgreSQL 的 `CURRENT_TIMESTAMP` 是带时区类型，写进不带时区的列时按**会话时区**折算，而容器设 `TZ` 只改进程环境、不改已建立连接的会话时区。⇒ 只要有一条路径不显式给这一列赋值，行时间就可能差一个时区。
- 覆盖面实测＝`app/` 与 `app/routes/` 内数据库侧时间函数（`func.now`、`CURRENT_TIMESTAMP`、`LOCALTIMESTAMP`）命中 0 处，ORM 侧 `default=utcnow` 始终显式供值 ⇒ 现况下该列默认值只是兜底，不参与窗口计算。因此「生产自然日边界」的剩余风险不在这一列，而在 `window_bounds`（`app/marketplace.py:306`）依赖进程时区；库会话时区与应用时区是否一致＝业主表第 5 行，仍记 未执行（需在入口机真库读会话时区并与容器 `TZ` 对撞）。
- 新谓词的索引代价＝窗口聚合按 `coalesce(charged_product_id, product_id)` 过滤，既有两条索引 `ix_usage_events_tenant_created`、`ix_usage_events_product_created`（`app/models.py:316`、`:317`）都无法被该表达式直接命中，产品维度退化成回表后过滤。登记为性能观察，未压测。

### 20.5 本轮新增仓内用例（执行范围与隔离方式，均在跑之前声明）

- 落点＝`tests/test_marketplace_quotas.py`，节点 23 → 27，新增 4 个，辅助件 3 个（`_with_fallback` 建一条只经降级可达的厂商与产品、`_answer` 造应答体、`_book_row` 直接写历史形状的账行）。
- 隔离方式＝`tests/conftest.py:3` 固定 `DATABASE_URL=sqlite+pysqlite:///./test.db`（相对工作目录的单文件替身库），并在导入期 `drop_all` ＋ `create_all`（表结构由模型元数据生成，所以新列在测试里不需要跑迁移）；0 次生产库连接；厂商由 `unittest.mock` 替身喂答复，0 次厂商流量。变异件跑在 `/tmp/m6-round/mut-root/` 的一次性源码副本里，仓库工作树未被触及，副本用完即删。
- 四个新节点覆盖＝① 降级应答的账行同时写对两个产品列、费用按应答厂商单价冻结、后续调用被裁决产品的上限拦住；② 窗口沿「被扣产品」读数、历史无归属行回落应答产品（两个方向各一条断言）；③ 流式降级只落一行且扣在被裁决产品上；④ 快照归属不受中途下架影响（见 20.3）。
- 读数＝目标模块单跑 27 过／0 红，退出码 0（4.07 秒）；全套 `pytest tests -q` 258 过／3 跳／0 红，退出码 0（25.78 秒）。
- 变异反证（改一次性副本里的产品代码，四件各打红，未变异基线在该副本上 0 红，证尺非恒红）＝

| 变异件 | 改的是哪条规则 | 打红的新节点数 |
| --- | --- | --- |
| M1 窗口按应答产品分组（退回本轮改法之前） | `app/marketplace.py:387` 的归属谓词 | 3 |
| M2 落账丢弃快照里的归属 | `app/usage.py:173` 的取值 | 2 |
| M3 流式入口不传归属 | `app/routes/tasks.py:405` | 1（只有流式节点覆盖该路径） |
| M4 落账把归属写成应答产品 | `app/usage.py` 的写入值 | 3 |

### 20.6 待裁与遗留（四类归位，裁定时点＝12-19 16:2x）

| 编号／事项 | 类别 | 现况 | 下一步（需业主点名才动） |
| --- | --- | --- | --- |
| F-1 流式入口不取租户锁、在途不计流式调用 ⇒ 并发可超扣（`app/routes/tasks.py:328`） | 独立问题（本轮新发现） | 未修，只登记 | 二选一：流式改走 `_admit_task_call` 同口径；或给流式加一条在途计数 |
| F-2 终态读作 failed 却已扣额，且账行无去重键（`app/execution.py:433-461`、`app/worker.py:123-141`、`migrations/versions/20261219_013_usage_events.py:47`） | 独立问题（本轮新发现） | 未修，只登记 | 落账并入终态同一次提交，或给 `(task_id, attempt)` 加唯一约束——两者都改对外语义 |
| F-3 `TaskOut` 原样回出 `config_snapshot`，内部裁决键外泄（`app/schemas.py:168`、`:174`） | 配置偏离（对外契约） | 未修 | 改白名单出参 |
| 未订阅产品经降级被触达（`app/providers.py` 的候选链不查订阅表） | 独立问题（业主 15:5x 明令单独登记、不因本轮修复关闭） | 仍 OPEN | 不在本轮射程，等另次裁定 |
| F-4 流式编码分支的裁决用 Agent 自身厂商／型号，未过路由规则（`app/routes/tasks.py:223` 对 `:325`） | 独立问题（影响面限于在途计数，编码路径本就 0 落账） | 未修 | 待裁是否统一到 `_model_selection` |
| 编码（OpenCode 运行时）任务不留账：闸门对在途生效，任务结束后不落行——写账点只有 `app/execution.py:347` 与 `app/routes/tasks.py:396` | 暂不实施（M4 口径＝只计模型调用） | 已登记 | 是否给编码任务计量，待裁 |
| 业主表第 1／3／5／7 行的真机验证（并发超扣／异步重试重复扣额／库会话时区／未订阅降级拦截） | 尚未验证 | 未执行 | 需真库＋多线程，或真实厂商 Token |
| 生产库升 `20261219_017`、api／worker 三份编排件合并重建、生产验收（业主表第 4／5／6 项） | 后续阶段事项（业主裁定暂缓） | 待点名 | 计量与测试闭合后由业主点名 |

### 20.7 三档现值（按 18:0x 起的强制分档口径）

- 已落地配置＝本轮 0 处新增配置；§19 那两件（账行归属列、编排件 `TZ`）仍停在工作树，7 份路径未变，生产库仍是 `20261219_016`，现役容器未装载本轮改动。
- 未验证的厂商接线＝降级扣额在真实厂商组合上 0 次验证；本轮全部降级读数来自替身应答。
- 未执行的真实请求＝真实厂商请求 0 次；业主表第 4／5／6 项按裁定继续暂缓。


## 21 计量正确性修复轮（业主 12-19 16:5x 裁定＝三批：先修计量、再修接口与路由、最后重新验收）

业主本轮裁定的三条硬约束＝「四项分别实施、分别测试、分别留证，不要一次性混合修改」＋「目前最重要的是保证：租户扣额准确、账单可信、重试语义明确」＋「当前项目应该进入：计量正确性修复阶段，而不是生产部署阶段」。冻结清单七项本轮全部未动＝生产库迁移 017／api 与 worker 容器重建／生产配置修改／真实厂商请求／未订阅产品降级绕过／编码任务是否计量。落盘面＝4 份产品代码＋2 份测试件，版本库写入 0 次。

### 21.1 F-1 流式入口并入同一道配额准入（业主建议原文＝统一流式和普通任务的配额准入机制，避免两套不同的并发控制逻辑）

- 改法＝流式调用在拨厂商之前先占位。`_open_stream_call`（`app/routes/tasks.py:83`）在同一段事务里锁租户行（`:104` 的 `FOR UPDATE`，数据库的行级排他锁写法）→ 过同一道闸门 `_marketplace_gate`（`:105`）→ 插入一条 `status="running"` 的任务行并把裁决产品写进快照（`:123`）→ 提交（`:137`）。在途计数 `open_calls_in_window`（`app/marketplace.py:341`）读的就是任务行快照里的裁决标记，所以普通任务与流式共用一条规则、共用同一份数据来源，不再存在第二套并发控制。
- 落账绑回那一行：`record_usage_event`（`app/routes/tasks.py:520`，函数定义 `app/usage.py:154`）把账行挂在这条任务行上并按快照里的裁决产品记账，终态与账行同一次提交（`:529`），窗口读数从「一条在途」直接变成「一条已落账」，中间没有两计或漏计的缝隙。
- 兜网＝没走完的流必须离开在途集合。拨厂商前的异常走 `:446`，答复已流出但被别的异常打断走 `finally` 段 `:570-571`（`if not published: _settle_stream_call(...)`，函数定义 `:142`）：用独立会话把仍停在 queued／running 的行改成终态，写不进只记异常日志、不影响响应。业主表第 1 行那条偏差由以上三段合起来消掉。
- 取消的口径与 worker 对齐：流结尾时若该行已被取消，取消保持终态、这一行不落账（判定在 `app/routes/tasks.py:498`），与「客户端走开的答复不计费」同一条规则。

### 21.2 F-2 计量语义三问先定档，再动事务边界

业主要求先明确计量语义（每次实际厂商调用是否收费／失败后重试是否再次收费／同一次尝试是否允许多条账行）再决定事务边界与去重约束。三问按本轮已落地代码定档如下，供业主复核＝

| 问 | 答 | 依据落点 |
| --- | --- | --- |
| 每次实际厂商调用是否收费 | 不按拨号次数收费。计费单位＝一次被闸门放行且拿到完整答复的调用，落一行；厂商没给出答复的调用一行不落 | `app/execution.py:348`（成功分支才写账）、`app/routes/tasks.py:520`（答复完整流出后才写账） |
| 失败后重试是否再次收费 | Celery 整次重跑（`app/worker.py:138` 的 `self.retry`）里只有拿到答复的那一轮落一行，失败轮次一行不落，因此一个任务最多一行。一次调用内部的厂商降级不额外落行，只在这行的 `attempt_count` 里记拨了几次 | `app/usage.py:77` 的 `attempted_vendor_calls`、`app/execution.py:399-432` 的失败分支 |
| 同一次尝试是否允许多条账行 | 不允许，且由结构保证：写账点唯一＋写账与终态同一次提交＋非终态失败不写账 | `app/execution.py:435-441` |

- 改法三处＝(1) 仍有下一次尝试时不再发布终态失败（`app/execution.py:416-420` 改置 `running` 且 `completed_at=None`）：改前一次未终态的重试就把任务判成 failed，服务端推送的观看者与轮询方会在任务仍活着时收到终态；(2) 成功分支的写账与终态在同一次提交里发布（`else` 段 `app/execution.py:441`），不再出现「已扣额但还在跑」或「已判失败却已扣额」两种形状；(3) 记忆写入挪到提交之后（`:442` 起），写不进只记审计并回滚该会话，厂商已交付的答复保住账行与终态，也不再因此多拨一次厂商。
- 数据库级去重键 `(task_id, attempt)` 需要新迁移，落在冻结清单「生产数据库迁移」那一项内＝本轮只登记不实施（见 21.10 第 1 行）。

### 21.3 F-3 任务详情改白名单出参

- 出口清点＝返回任务体的接口只有四枚，全部走同一个出参模型：`app/routes/tasks.py:580`（提交）、`:683`（列表）、`:700`（详情）、`:708`（取消）；`app/routes/tasks.py:283` 的流式接口只回数据流不回任务体；`app/routes/admin.py` 只回任务计数不回任务行；`app/schemas.py:178` 的 `TaskOut` 之外没有第二处序列化点。所以白名单落一处即覆盖全部出口。
- 改法＝`app/schemas.py:164` 列出十枚允许出参的键（型号、型号参数、厂商标识、档位、路由裁决、工具清单、记忆模式、执行后端、路由决策、执行计划），`:192-199` 的投影校验器只保留列出的键，并把密钥密文块换成 `model_api_key_configured` 布尔（只说配了没配，不给正文）。
- 明确留在内侧的键＝`marketplace_product_id`（内部裁决标记）、`model_api_key_encrypted`（加密后的厂商密钥）、`coding_workspace`、`opencode_base_url`（内部运行时寻址）。
- 选白名单而不是选黑名单的理由＝以后往快照里新加的键默认出不去，要出去必须有人把它列进这张表。库内快照一字不动，闸门与 worker 仍读全量（`app/marketplace.py:351`、`app/execution.py:94-95`）。

### 21.4 F-4 编码分支统一裁决入口

- 改法＝`stream_task` 在分支之前调一次 `_model_selection`（`app/routes/tasks.py:302`）定出厂商、型号、档位、路由裁决，编码分支与对话分支共用这份结果；编码分支的准入改走 `_admit_task_call(db, tenant, provider_id, model)`（`:317`），快照写裁决后的 `model`、`model_provider`、`model_route` 与裁决标记（`:336`）。提交任务入口同口径（`:615` 选型号、`:618` 准入），原对话分支里那次重复的 `_model_selection` 调用已删除，两处只剩一个裁决入口。
- 两处对外行为变化（主动申报，业主复核第 4 行相关）＝
  1. 编码的流式调用现在可能在入队阶段返回 422（请求写法不合规则被拒）：路由规则被停用或规则名写法非法、或 Agent 自填的带命名空间型号写法非法时。改前这些写法在编码路径上不校验，直接按 Agent 自身字段放行。
  2. 路由规则现在会改写编码任务的型号：`app/execution.py:95` 取快照里的型号交给 OpenCode 运行时（在本机跑编码代理的那个服务），命中规则的编码调用因此按规则型号执行，与 `POST /v1/tasks` 既有行为一致。

### 21.5 本轮改动面

| 文件 | 本轮改的内容 |
| --- | --- |
| `app/routes/tasks.py` | F-1 的流式占位与兜网、F-4 的统一裁决入口 |
| `app/execution.py` | F-2 的非终态不发失败、写账与终态同一次提交、记忆写入后置 |
| `app/schemas.py` | F-3 的出参白名单 |
| `app/marketplace.py` | 在途计数 `open_calls_in_window`（F-1 的数据来源） |
| `app/usage.py` | 写账函数带任务行与裁决产品（F-1 与 F-2 共用） |
| `tests/test_marketplace_quotas.py` | 新落 9 枚用例，其中 2 枚是旧用例改写（删 2 增 2），净＋7 |
| `tests/test_usage_events.py` | 新落 2 枚用例（记忆写入失败、worker 重试） |

### 21.6 新增用例逐枚（每枚钉住一条行为）

| 用例 | 钉住的行为 | 对应缺陷 |
| --- | --- | --- |
| `test_a_streamed_answer_books_one_row_under_a_task_row_of_its_own` | 流式答复结束后：账行 1 条且带任务号，任务行终态 succeeded | F-1 |
| `test_a_stream_that_never_completes_books_nothing_and_spends_no_ceiling` | 流没走完时不落账，且走完窗口后不再占额 | F-1 |
| `test_an_in_flight_stream_already_spends_the_ceiling_it_was_admitted_under` | 日上限 1 时第二路调用在首路仍在途中被拒 429（用量上限拒绝），正文点名「0 booked in usage_events + 1 task(s) still queued or running」 | F-1 |
| `test_an_error_other_than_the_vendors_releases_the_admitted_stream_row` | 非厂商异常打断流之后，占位行被释放，后续调用不被卡死 | F-1 |
| `test_a_stream_whose_conversation_write_fails_is_still_booked_once` | 记忆写不进仍保住 1 条账行与 succeeded 终态 | F-1 次序 |
| `test_a_cancel_during_a_stream_leaves_the_cancel_terminal_and_books_nothing` | 流中被取消：取消保持终态、不落账 | F-1 |
| `test_the_body_a_tenant_reads_names_no_admission_stamp_and_no_credential` | 租户读到的任务体里没有裁决标记与密钥键，库里那一行仍有；详情接口投影与提交响应一致 | F-3 |
| `test_a_snapshot_key_nobody_listed_is_not_visible_by_default` | 快照里新增一枚没人列进白名单的键，出参里读不到它 | F-3 |
| `test_the_coding_branch_judges_the_routed_vendor_like_the_other_route` | 编码的流式与异步两条路花同一份额度上限，行内记录命中规则后的厂商、型号、规则名 | F-4 |
| `test_a_failed_conversation_write_keeps_the_ledger_row_and_the_terminal_state` | 账行随终态先提交；记忆写入失败不改终态、也不再多拨一次厂商 | F-2 |
| `test_a_worker_retry_books_only_the_attempt_that_answered` | 按 worker 自己的入参形状跑两轮：第 1 轮失败＝0 账行且行仍 running、`completed_at` 为空；第 2 轮答复＝1 条账行、`attempt_count` 1、总拨号 2 次、终态 succeeded | F-2 |

### 21.7 本轮实测读数

- 单件读数以未变异副本作控制：`tests/test_marketplace_quotas.py` 34 过／0 红（17:17:41 控制副本，7.72 秒），`tests/test_usage_events.py` 7 过／0 红（17:15:16 控制副本，0.72 秒）。
- 全套 `pytest tests -q`＝267 过／3 跳／0 红，退出码 0，29.82 秒（17:15:27 起、17:15:59 结束）。
- 与 §20.5 那轮基线 258 过／3 跳对账＝净＋9 枚，与 21.5 的新增数吻合。节点数按 `--collect-only` 实测＝quotas 34、usage 7、api 36、phase_b_e2e 11。

### 21.8 变异反证（六份驱动件、17 个变异件）

驱动件一律在 `/tmp` 的一次性副本里改产品代码，仓内代码不被触碰；每份先跑未变异副本，只有它 0 红才承认后面的红来自变异。期望红名一律手写，不用被测代码算出来。「命中」＝红名与手写期望集合一致；「其余红」＝该变异顺带打红的同件其他用例，如实列出。

| 变异件 | 改坏的那条规则 | 驱动件 | 命中 | 其余红 |
| --- | --- | --- | --- | --- |
| f2-M1 占位行不写裁决标记 | 在途计数看不见流式（＝F-1 原状） | `/tmp/f2-round/mutate2.py` | 1 | 2 |
| f2-M2 去掉没走完时的释放兜网 | 异常退出的流永久占额 | 同上 | 1 | 0 |
| f2-M3 落了账但行仍留在在途集合 | 同一次调用被窗口计两次 | 同上 | 1 | 3 |
| f2-M6 取消不再优先于流结尾 | 取消的答复被计费 | 同上 | 1 | 0 |
| f6-M17 流式记忆写入失败改致命 | 写不进记忆就丢掉已交付的答复 | `/tmp/f6-round/mutate6.py` | 1 | 0 |
| f2-M4 提交排在记忆写入之后 | 落账与终态不同提交（＝F-2 原状） | `/tmp/f2-round/mutate2.py` | 1 | 0 |
| f2-M5 worker 侧记忆写入失败改致命 | 已交付答复因记忆失败而丢掉账行 | 同上 | 1 | 0 |
| f5-M14 非终态失败重新发布 failed | 重试途中的任务被判终态 | `/tmp/f5-round/mutate5.py` | 1 | 0 |
| f5-M15 答复落两次账 | 一次答复产生两条账行 | 同上 | 4 | 0 |
| f5-M16 没答复的轮次也落账 | 失败轮次被计费 | 同上 | 1 | 0 |
| f3-M7 出参不做投影 | 快照原样回给租户 | `/tmp/f3-round/mutate3.py` | 2 | 0 |
| f3-M8 白名单里多列裁决标记 | 内部裁决键外泄 | 同上 | 2 | 0 |
| f3-M9 不派生密钥是否配置 | 出参丢掉替代读数 | 同上 | 2 | 0 |
| f4-M10 编码分支退回按 Agent 自身字段准入 | 上限判错产品（＝F-4 原状） | `/tmp/f4-round/mutate4.py` | 1 | 0 |
| f4-M11 准入用规则型号、行内记 Agent 型号 | 账与行不一致 | 同上 | 1 | 0 |
| f4-M12 准入用规则厂商、行内记 Agent 厂商 | 账与行不一致 | 同上 | 1 | 0 |
| f4-M13 行内丢掉路由裁决 | 下游看不出是哪条规则放行 | 同上 | 1 | 0 |

- f5-M15 的期望集合＝该文件内四枚断言「一次答复一条账行」的用例（含 worker 重试那枚）。首轮把期望写成单枚时读作「未反证」，原因是这个变异本就该同时打红同文件另三枚兄弟用例，属期望集合写窄，不是尺子失效；改成一变异一期望集后复跑成立（17:15:16）。
- f4-M11 首轮确实读作「未反证」，根因在我这侧：替身规则选的型号与既有探针型号同值，`snapshot["model"]` 那枚断言分辨不出「规则型号」与「Agent 型号」。改 helper 支持独立型号并让规则指向一枚只有该厂商才有的型号后，红落在目标断言上（17:09:42）。
- 早期 f1 驱动件的第 4 枚变异件锚点（流式记忆写入失败改致命）在 F-2／F-4 改版后正文已不存在，17:16:52 那轮读作「锚点未命中」，该形状改由 f6-M17（17:17:41）重新取证；f1 那一条读数不作本轮证据。f3 驱动件为赶在改版后复测整轮重跑，17:18:48 收口，控制副本仍是 34 过／0 红。

### 21.9 重新验收（对业主五项重点逐行）

| 业主重点 | 判定 | 证据与边界 |
| --- | --- | --- |
| 1 流式并发请求不会突破配额 | 规则层过；真并发未执行 | 21.6 第 3 枚的在途拒 429 读数＋f2-M1／M2／M3 反证。真并发那一格仍记未执行：`tests/conftest.py` 的替身库是 SQLite（一种单文件数据库），它忽略 `FOR UPDATE`，行锁语义在这套测试库里测不出，判据要落真库＋多线程 |
| 2 同一任务重试不会产生非预期重复账行 | 过 | 21.6 第 11 枚（worker 入参形状两轮）＋f5-M14／M15／M16 三把反证。数据库唯一约束仍缺，登记在 21.10 第 1 行 |
| 3 任务详情不暴露内部字段 | 过 | 21.6 第 7／8 枚＋f3-M7／M8／M9 三把反证；出口清单在 21.3 第一条已穷举（四枚返回任务体的接口＋一处出参模型） |
| 4 编码分支路由符合统一规则 | 过 | 21.6 第 9 枚＋f4-M10～M13 四把反证；两处对外行为变化已在 21.4 申报，待业主复核 |
| 5 原有 258 条测试及新增用例全部通过 | 过 | 267 过／3 跳／0 红、退出码 0（17:15:59），节点对账见 21.7 |

### 21.10 遗留事项四类归档（归档时点＝12-19 17:2x）

| 事项 | 类别 | 现况 | 下一步 |
| --- | --- | --- | --- |
| `(task_id, attempt)` 唯一约束缺位 | 后续阶段事项（需生产库迁移，业主已冻结） | 「一条答复一条账」只由代码结构保证，库层无约束 | 业主点名迁移批次时一并落 |
| 真并发超扣、客户端 socket 级断连、Celery 进程内的真实重试环 | 尚未验证 | 本轮一律用替身应答与直接调用 `execute_task`，未起多线程、未起 worker 进程、未用真库 | 需真库＋多线程＋真 worker，或业主另批点名 |
| 流式答复按 0 词元落账（厂商未在数据流里回计数，`app/routes/tasks.py:525` 传 `usage=None`） | 独立问题 | 账行可见且 `vendor_reported_usage` 标 False，但词元为 0，账单只能按次不能按量 | 待裁是否要求流式按量（需在流请求里带用量回传开关） |
| 长期记忆抽取的厂商调用不落账（`app/execution.py` 的抽取段与流式尾部抽取） | 独立问题（本轮新登记，候选编号 F-5） | 真实拨了厂商但未进账，与「只计对话」口径一致但未由业主确认 | 待裁定是否纳入计量口径 |
| 未订阅产品经降级链被触达 | 独立问题（业主 15:5x 明令单独登记，不因本轮修复关闭） | 仍 OPEN | 等另次裁定 |
| 编码任务结束后不落账（占位在途、无账行） | 暂不实施（M4 里程碑口径＝只计模型调用） | 上限对在途生效，账单不含编码 | 待裁是否给编码任务计量 |
| `ix_usage_events_product_created` 在归属回退谓词下的可用性 | 独立问题（§20 已登记） | 仍在 | 待裁 |
| F-4 的两处对外行为变化 | 已落地登记 | 见 21.4 | 请业主复核；不接受则回退编码分支的校验范围 |
| 现役 api／worker 容器未装载本轮改动 | 后续阶段事项（冻结清单第 2 项） | 改动停在工作树 | 业主点名重建 |
| 版本库写入 | 未执行（入口 §4 永久禁止事项，需逐条点名） | 本轮 0 次 | 由 Owner 本人提交 |

### 21.11 三档现值

- 已落地配置＝本轮 0 处配置改动、0 项新增开关；改动只在工作树（4 份产品代码＋2 份测试件）。生产库 0 次迁移（版本本轮未复测，§20.7 那格的读数仍是最近一次入账值），现役 api／worker 容器未装载本轮代码。
- 未验证的厂商接线＝本轮全部扣额、落账、路由读数来自两枚替身应答点（`app.providers.chat_completion` 与 `app.providers.chat_completion_stream`）；真实厂商组合上的降级扣额与编码路由 0 次验证。
- 未执行的真实请求＝真实厂商请求 0 次；容器重建 0 次；生产库迁移 0 次；版本库写入 0 次。

## 22 计量口径纠正轮（业主 12-19 17:5x 裁定＝F-1～F-4 验收定档 ＋ 唯一键口径必须先纠正）

本节只做口径与登记，产品代码、迁移件、测试件本轮零改动。业主 17:5x 原文要点照录在 22.1～22.5。本节作废三处旧键名写法＝§20.6 表内「或给 `(task_id, attempt)` 加唯一约束」那格、§21.2 末条、§21.10 表首行；三处按只增不改保留原文，读到时以 22.2 为准。

### 22.1 验收表（业主 12-19 17:5x 给出的定档）

| 项目 | 业主裁定 | 依据（业主原话摘要） |
| --- | --- | --- |
| F-1 流式并发准入 | PASS（规则层） | 已统一锁、闸门、任务占位 |
| F-1 真并发 | NOT EXECUTED | SQLite（单文件测试数据库）不具备真实行锁验证能力 |
| F-2 失败与重试事务 | PASS（现有测试范围） | 失败不落账，成功与终态同事务提交 |
| F-3 白名单出参 | PASS | 内部字段不再向租户暴露 |
| F-4 统一路由裁决 | PASS（实现层） | 两条路径使用同一裁决入口 |
| 全量测试 | PASS | 267 过、3 跳、0 红 |

- 业主特别强调且本节固化＝F-1 不得写成"真并发已经通过"；上述 PASS 只覆盖规则层与实现层。
- 业主对本轮总体定性＝四项实现方向正确、267 条通过是积极结果，但不进入生产部署；当前处于计量正确性修复阶段。

### 22.2 唯一键与「一任务一账」的口径纠正（业主指出的结构性问题，成立）

业主指出＝计量语义说"一个任务最多一条账行"，但拟议约束 `UNIQUE(task_id, attempt)` 只能保证同一任务同一 attempt 不重复，100/1、100/2、100/3 三行照样合法，因此库结构与业务语义不一致。该指认成立，且比"不一致"更严重：

- 盘上现况＝`usage_events` 表根本没有 `attempt` 这一列。表内与尝试相关的列只有一枚 `attempt_count`（`app/models.py:312`、`migrations/versions/20261219_013_usage_events.py:31`），含义是"这次调用真拨了几次厂商"（`app/usage.py:77` 的 `attempted_vendor_calls`），不是"第几轮重试"。上一轮那枚键名对着一个不存在的列 ⇒ 我上轮的口径写错，此处认领，不作解释性淡化。
- 库层去重现状＝完全没有。`task_id` 上只有普通索引（`migrations/versions/20261219_013_usage_events.py:47` 显式 `unique=False`），所以"一任务一账"目前只由代码结构保证（写账点唯一 `app/execution.py:348` ＋ 与终态同一次提交 `:441` ＋ 非终态失败不写账），库层不设闸。
- 采用键（业主 17:5x 建议，本节定为唯一口径）＝`UNIQUE(task_id)`。若将来需要按执行尝试分别计量，另行设计 attempt 级计量模型，不提前混入本方案。

键定档后必须一起认下的两条边界（都来自盘上现况，不是假设）：

| 边界 | 实测出处 | 后果 |
| --- | --- | --- |
| `task_id` 可空且外键动作是 `SET NULL` | `app/models.py:299-301`、013 迁移 `:21` 与 `:41-46` | 任务行被删后账行的 `task_id` 变空；PostgreSQL（生产用的关系数据库）与 SQLite 都把 NULL 视为互不相等，唯一键管不到这些行 |
| 已有直插账行的 `task_id` 就是空 | `tests/test_marketplace_quotas.py:243`、`:1023` 两处均未传 `task_id` | 加约束不影响这两枚用例；同时说明「一任务一账」只约束挂在任务上的行，历史造数与将来的非任务类账行天然在约束之外 |

- 与 22.4 第 2 项的连带关系＝若把平台内部成本（记忆抽取这类不扣租户配额的调用）写进同一张表并带上同一枚 `task_id`，`UNIQUE(task_id)` 会直接拒绝写入。所以内部成本要么另立落点，要么 `task_id` 置空，不能靠放宽这枚键解决。
- 加了这枚键之后失败形状会变＝重复落账从"静默多写一行"变成"写入抛约束冲突"（现写账走保存点，`app/usage.py:86-88`），落账实现时须同时决定冲突怎么处理，不能让它把已交付的答复打成任务失败。

### 22.3 唯一键的落点与执行时机（按业主 17:5x 第 2 项裁定）

- 生产迁移 017 保持不动；本轮不新增、不执行任何生产库迁移。
- 新键单独编号（留待业主点名批次，现值口径＝在 017 之后取下一号）。
- 本轮不在仓内落迁移件，也不在 `app/models.py` 加 `UniqueConstraint`，理由＝现役栈的 migrate 步骤会把仓内待执行迁移一次性全跑，落文件等于把"提前执行"的路铺上；键名口径先定档，写入随迁移批次一起做。
- 未落地前，账行的去重仍只由代码结构保证，这一点在验收件里不得写成"库层已保证"。

### 22.4 三项待裁事项的定档（业主 17:5x 第三节）

| 事项 | 业主定档 | 本节登记内容 |
| --- | --- | --- |
| F-4 的对外行为变化 | 暂不接受为既定产品行为，统一路由实现保留 | 两项单独登记：(1) 编码流式调用原本可能成功、现在会返回 422（路由规则停用或命名非法时，判定在 `app/routes/tasks.py:302`）；(2) 路由规则会改写编码任务的型号。理由照录＝统一裁决方向正确，但型号改写需要明确产品语义，422 属对外契约变化，不能因内部代码统一而默认对外行为获批。若终判不认，回退面＝编码分支不走这次统一裁决调用 |
| 流式答复按 0 词元落账 | 接受 | 有完整答复但厂商未在数据流里回用量统计（`app/routes/tasks.py:525` 传 `usage=None`），账行仍可见且 `vendor_reported_usage` 标 False；账单按次不按量即为当前口径 |
| 长期记忆抽取不扣租户配额 | 接受，但业主要求保留内部成本统计能力 | 口径差别照录＝不计入租户账不等于不记录平台成本；平台成本不应成为不可观测数据 |

- 抽取段的现况读数（本轮新量）＝`app/memory.py` 三处拨厂商（`:146` 合并、`:218` 抽取、`:251` 压缩）全部只读日志，仓内既无账行、也无调用次数／词元／耗时统计。所以"保留内部成本统计能力"目前是待建设项，不是已具备能力。
- 因此第 5 阶段的工作是把内部成本口径设计清楚（落点、是否另立表、与 22.2 连带约束的关系），而不是把租户账扩到抽取调用。

### 22.5 下一阶段顺序（业主 17:5x 第四节照录，状态按业主给定值）

| 顺序 | 工作 | 状态 |
| --- | --- | --- |
| 1 | 核对 F-2 唯一键与一任务一账语义 | 本节完成口径纠正（22.2 定为 `UNIQUE(task_id)`）；键写入仓内随迁移批次，按业主令本轮不执行 |
| 2 | 真 PostgreSQL 并发验证 F-1 | NOT EXECUTED |
| 3 | 验证真实 worker（异步任务进程）重试与事务恢复 | NOT EXECUTED |
| 4 | 明确 F-4 两项对外行为 | PENDING（已按 22.4 登记为暂不接受、实现保留） |
| 5 | 登记流式零词元、长期记忆内部成本口径 | 租户账侧已定档（22.4 第 2、3 行）；内部成本口径设计为 PENDING |
| 6 | 再进行完整验收 | PENDING |

- 业主收口清单照录＝① 一任务一账与数据库唯一键一致 ② 真 PostgreSQL 并发验证 ③ 真实 worker 重试验证 ④ 编码任务路由变化的对外契约；其中①必须先纠正设计口径，否则代码层声称一任务一账、库层却允许一任务多账。

### 22.6 本轮写入面与未执行清单

- 写入面＝本节一段文档追加（`docs/model-marketplace-plan.md` 尾部），产品代码 0 行、测试代码 0 行、迁移件 0 份、配置文件 0 处。
- 未执行＝pytest 本轮 0 次；生产库迁移 0 次；api／worker 容器重建 0 次；真实厂商请求 0 次；版本库写入 0 次；真并发与真实 worker 重试环各 0 次。
- 现况复测两则（本轮实测，非引用旧值）＝`app/` 与 `tests/` 下无任何文件修改时间晚于 17:15:59，故 §21.7 的 267 过／3 跳／0 红 仍是当前树的有效读数；本文件被 `.gitignore:8` 的 `docs/*` 规则挡住、未进版本库（`git ls-files` 无该路径），因此本节口径只存在于本地盘，仓库里读不到＝需要业主裁定是否换一份被跟踪的文档承载计量口径。
- 版本库现况另一读数＝分支头提交已沿同一条线推进到 `0046f4c`（会话开始时为 `1931a4a`，已核为祖先关系），且 `app/models.py` 处于已修改、`migrations/versions/20261219_017_usage_charged_product.py` 处于未跟踪状态，均非本轮所改，归并行执行者。

### 22.7 三档现值（承接 §21.11，口径以本节为准）

- 已落地配置＝0 处配置改动；键的口径已定档为 `UNIQUE(task_id)`，但仓内未落迁移件与模型约束，即"设计已定、结构未改"。
- 未验证的厂商接线＝不变，仍全部来自替身应答点；真实 worker 重试环与真库并发两项按业主定档为未执行。
- 未执行的真实请求＝0 次；生产写入＝0 次。

## 23 口径定档与文档落点轮（业主 12-20 00:2x 裁定＝设计口径 PASS、代码实施 NOT EXECUTED、生产迁移 NOT EXECUTED）

本轮按业主令不再打开 F-1～F-4 的实现；改动面只有文档。

### 23.1 业主裁定表（12-20 00:2x 照录）

| 事项 | 裁定 | 依据（业主原话摘要） |
| --- | --- | --- |
| 唯一键采用 `UNIQUE(task_id)` | PASS | 与一任务最多一条账行一致 |
| 不采用 `(task_id, attempt)` | PASS | `attempt` 不存在，`attempt_count` 含义不同 |
| `task_id` 可空 | 接受 | 唯一键不约束 NULL 行 |
| 任务删除后 `SET NULL` | 接受 | 保留历史账行，但失去任务关联 |
| 内部成本与租户账分离 | PASS | 避免唯一键冲突及租户计费污染 |
| 重复落账冲突处理 | PENDING | 必须避免已交付答复被约束异常转成任务失败 |

- 业主对本轮的定性照录＝本轮处理正确，尤其发现 `attempt` 列根本不存在这一点，及时阻止了错误迁移设计。
- 实施边界四条照录＝017 不动；暂不新增迁移；暂不修改 `app/models.py`；暂不执行生产迁移；唯一键设计先在文档定档。

### 23.2 业主补充的两条实施要求（登记为键落地时的硬前置）

1. 历史重复数据检查＝未来实施唯一键前，必须先检查是否存在重复的非空 `task_id`，否则迁移直接失败。检查式已入受版本控制的文档：`SELECT task_id, count(*) FROM usage_events WHERE task_id IS NOT NULL GROUP BY task_id HAVING count(*) > 1`；非零时先按口径收敛再建键，保留哪条由业主裁。
2. 幂等处理要求＝重复落账要设计成幂等，不能简单捕获异常后掩盖其他数据库错误。落地口径＝写账前按 `task_id` 判定是否已有账行，约束冲突只允许掩盖「同一任务已有账行」这一种情况，其余数据库错误原样抛出并留日志；已交付答复不得因约束异常改判为任务失败。

### 23.3 文档落点（业主第 4 项裁定的执行结果）

- 业主裁定照录＝使用一份已纳入版本控制的正式方案文档承载 §22 的有效口径；不为这一项修改 `.gitignore`；不让关键设计长期只存在于本地未跟踪文件；迁移时保留原始证据与历史更正记录，避免覆盖旧结论。
- 受版本控制文档现值＝仓库内只有四份 Markdown 被跟踪：`README.md`、`demo/README.md`、`docs/opencode-integration-checklist.md`、`docs/phase-b-plan.md`。后两份与本主题无关（OpenCode 接入专题），`demo/README.md` 是示例件；故选 `README.md` 作承载件，新增一节 `## 模型用量计量口径`（插在「幂等、回调出网与数据完整性」与「认证边界与可观测性」之间，现值第 151 行起）。
- 本件（未跟踪）继续承载过程证据与逐轮读数；受控件承载有效口径。两份文档的分工已在 `README.md` 该节末条写明，避免以后误读本件为唯一有效源。
- 证据保留＝§20～§22 原文一字未改，只尾追加本节；`README.md` 的写入是纯新增（diff 只有一个 `a` 块 `150a151`，13 行），其余字节保持不动；写前 0444 副本＝`~/backups/hermes_readme/before-metering-20261220-002324.md`。
- 版本库写入仍为 0 次（入口 §4 永久禁止事项）；受控文档的提交由业主本人执行。

### 23.4 平台内部 AI 调用成本统计＝登记为 PENDING 设计任务

- 业主裁定照录＝接受修正后的事实（目前三处长期记忆厂商调用没有独立成本统计能力），登记为「PENDING：平台内部 AI 调用成本统计设计」，后续需明确六项＝① 独立成本表还是其他落点 ② 厂商调用次数 ③ 输入输出词元 ④ 调用耗时 ⑤ 失败调用如何记录 ⑥ 与租户账及 `UNIQUE(task_id)` 的隔离关系；并明确禁止把平台内部调用混入租户配额。
- 实测支撑（本轮量）＝`app/memory.py` 三处拨厂商（合并、抽取、压缩）之后只读日志，仓内无账行、无调用计数、无词元／耗时读数，所以该项是待建设而非待文档化。

### 23.5 一处旧表述的更正（编码任务计量）

- §21.10 表内「编码任务结束后不落账（占位在途、无账行）」这行口径过宽，本轮实测更正＝**异步编码任务会落账**（`app/execution.py` 的成功分支被 hermes 与 opencode 两种后端共用，写账点唯一），**只有流式编码路径不落账**（`app/routes/tasks.py` 的 `coding_event_stream` 全程没有写账调用）。
- 「编码任务是否计量」仍按业主既定档位保持待裁，本更正只修事实描述、不改裁定。

### 23.6 并发树面新读数（影响旧读数的有效性）

- 本机时间＝12-20 00:2x。自 §21 收口（12-19 17:15:59）后，`app/` 与 `tests/` 下已有十余份文件被并行执行者改动（00:14～00:21 一批，含 `app/config.py`、`app/auth.py`、`app/throttle.py`、`app/main.py`、`app/routes/{marketplace,providers,admin,tasks}.py`、`tests/conftest.py`），且四份受控文档中的 `README.md` 与两份 OpenCode 件当时均处于已修改状态。
- 因此**「267 过／3 跳／0 红」只能作为 §21 那一时点的入账读数，不得引用为当前树的现况**；本轮按业主令未重跑测试（pytest 0 次）。若需要现况读数，请点名重跑。
- 本轮唯一一次以「当前树」为对象的实测＝写账点与流式编码路径的调用位置复核（只读），以及受控文档清单与差异统计（只读）。

### 23.7 下一步（业主第 5 项四项的状态）

| 顺序 | 工作 | 状态 |
| --- | --- | --- |
| 1 | §22 有效口径同步到受版本控制的正式文档 | 已执行（`README.md` 新增一节；本件 23.3 记录落点与分工） |
| 2 | 登记 `UNIQUE(task_id)` 的历史重复数据检查 | 已登记（23.2 第 1 项，并写入受控文档） |
| 3 | 登记重复落账幂等处理要求 | 已登记（23.2 第 2 项，并写入受控文档） |
| 4 | 单独建立平台内部成本统计设计任务 | 已登记为 PENDING（23.4，六项待定）；正式任务件待业主指定落点，本轮不自建 |

### 23.8 本轮写入面与未执行清单

- 写入面＝`README.md` 新增 13 行（纯追加）、本件尾部新增本节；产品代码 0 行、测试代码 0 行、迁移件 0 份、`app/models.py` 0 行、`.gitignore` 0 行（按业主令不动）。
- 未执行＝pytest 0 次（按 23.6，现况读数需业主点名重跑）；生产库迁移 0 次；api／worker 容器重建 0 次；真实厂商请求 0 次；版本库写入 0 次；真 PostgreSQL 并发 0 次；真实 worker 重试环 0 次。

## 24 M3 闭口轮（业主 12-20 01:0x 令＝「针对读数进行修复 达到目标M3闭口」）

采集时刻＝本轮全部实测落在 12-20 00:5x～01:3x +0800。开工时业主已见过的现况读数＝全套 **2 红／276 过／8 跳**（§23.6 之后首次整树重跑）。本轮按该读数逐项修复，并把 M3 行的判据在**两种数据库引擎上各取一遍**。

### 24.1 「M3」的两读与本轮取哪一读

仓内只有 `docs/model-marketplace-plan.md` 用过 M3 这个记号，两处：

- §6 第 171 行的批次行＝**M3＝订阅申请与审批闭环**，判据两格＝「通过／驳回／重复申请三条路径读数齐」＋「管理员密钥打租户接口仍全 403（无权限）不回归」，反证＝「用改动前镜像跑同请求应出现越权读数」，回滚＝「表回退＋接口注销」。
- §21 第 1094 行的计量重新验收表第 1 格＝「流式并发请求不会突破配额」，业主 12-19 17:5x 明确「F-1 不能写成真并发已经通过」，当时那一格记「真并发未执行」。

两读本轮都补：前者按 §18 的闭口口径重取判据读数并补新反证（24.5），后者在真 PostgreSQL 上第一次取到并发读数并做了摘锁对照（24.4 的 L1 格）。若业主所指只是其一，另一读按登记处理。

### 24.2 五处红与一处偏差的根因与修法（本轮唯一的产品／测试改动面）

改动面＝**测试代码 5 份件；产品代码 0 行、迁移件 0 份、`app/models.py` 0 行**（业主 12-20 00:2x 的四条实施边界原样保持）。逐处：

| 号 | 红位 | 根因（实测，不是推断） | 修法 |
| --- | --- | --- | --- |
| 红-1 | `tests/test_providers.py:680` | 并行线把 `read_protocols` 改成带 `request` 形参（`app/routes/providers.py:98`），旧调用少传实参＝`TypeError: missing 1 required positional argument: 'request'` | 改传 `SimpleNamespace(headers={}, client=None)` 替身；`require_admin` 只经 `app/throttle.py` 读 `request`，该地址函数对 `None` 回 `"unknown"`，替身形状与被测端点实际所需一致 |
| 红-2 | `tests/test_marketplace_quotas.py` 编码分支那条（原 779～867 行） | 断言 `assert 3 == 2`：同一个设置 `settings.task_max_attempts_seconds` 被两处共用——`app/routes/tasks.py:390` 拿它当流式轮询上限，`app/marketplace.py:377` 拿它当在途行回收预算。默认值实测 **1035 秒**（＝重试上限 3 ×（单次上限 300 ＋ 30）＋退避 ＋ 30）。用例入队被打桩，占位行既不会被回收也会让流式循环等满 | 把一条用例拆成两条（`tests/test_marketplace_quotas.py:833`、`:865`）＋两份模块级前置件（`:779`、`:824`）；把该设置按钉到 2 秒，并让拒绝在**任何等待之前**判定完（先异步占位、再打流式），使断言不再依赖等待时长 |
| 红-3 | `tests/test_postgres_paths.py`（并行线新建，此前任何环境都没跑过）4 格 | 外键在 SQLite 上默认不生效，该件的替身数据因此按「无外键」写：`_seed` 把租户／厂商／产品放进同一次 `add_all` ＋ 一次 flush（原 `:74`），SQLAlchemy 2.1.10 对**只有 `ForeignKey` 列、没有 `relationship` 的行不给插入次序**——四格探针实测（`/tmp/m3close/pgdiag.py`）：三种摆放（`add_all([vendor, product])`／两次 `db.add`／反序 `add_all`）打出的都是**先 `INSERT INTO model_products`**，父行没落盘就撞外键；把厂商单独先 flush 的那格两条语句顺序正确且过 | `_seed` 改两步 flush（`tests/test_postgres_paths.py:75`～`:80`）；并发那格改捕获 `HTTPException`（`:146`）——`_marketplace_gate` 在 `app/routes/tasks.py:60-69` 把 `MarketplaceError` 转成 `HTTPException` 抛出，原来的 `except MarketplaceError` 抓不到，线程里未捕获＝`outcomes` 少一项而断言只看到 `['admitted']` |
| 红-4 | `tests/test_api.py::test_session_memory_is_summarized_and_rotated`（只在 PostgreSQL 红） | 同一族：`memory_sessions` 对 `tenants` 与 `agents` 各有一枚真外键，替身直接写合成 id | 先落租户行再落 Agent 行（`tests/test_api.py:1207`、`:1210`），用例末尾按 Agent→租户次序清掉（`:1251`、`:1252`），同库重跑一次仍过＝无残留 |
| 红-5 | `tests/test_postgres_paths.py::test_semantic_search_ranks_by_stored_vector_only_on_postgres`（单跑过、整树跑红） | 用例自己构造了并列：查询向量与两条存储向量分别是 `[1,0,…]` 与 `[0.5,0,…]`，**余弦距离不看长度**，二者距离都是 0；名次由堆页摆放决定，所以整树跑时翻成 `['halfway match', 'exact match', 'orthogonal']`。原用例说明里「只差在一个轴上」那句把长度当成了方向 | 三条向量改为方向各异（`:326` 新增 `angled()`）＝`[1,0,…]`／`[1,1,…]`／`[0,1,…]`，距离分别 0／约 0.293／1；`dims < 2` 时跳过该件；说明句同步改写 |
| 偏差-1 | `tests/test_marketplace_subscriptions.py::test_a_subscription_whose_product_row_vanished_still_lists` | 该件的用例说明自己写了「在生效的一侧行随产品同去（外键级联）」，正文却断言「订阅行本身留下」——在部署引擎上删产品必然带走订阅行（实测 `assert [] == ['09bf0b90-…']`），与 §16.2 已录的「删产品行→订阅行随之为 0」互相矛盾；SQLite 侧看不见纯属外键没生效 | 改写该节点（`:417` 起）＝降级出参经 `subscription_entry(row, None)` **直取**，两种引擎都跑得到；删产品后的行归属按引擎分读＝PostgreSQL 断言级联已生效、SQLite 断言孤儿行仍能列出且不报错。新增 `:15`／`:18` 两行 import |

### 24.3 双引擎读数（本轮终值，引用前重测）

| 口径 | SQLite（默认替身库） | PostgreSQL 16 ＋ pgvector（隔离库 `probe_m3final`，端口 15434） |
| --- | --- | --- |
| 本轮开工时 | 2 红／276 过／8 跳（`/tmp/m3close/baseline.txt`） | 从未跑过整树 |
| 修完后整树 | **279 过／8 跳／0 红**，29.67 秒，退出码 0（`sqlite-private.txt`） | **284 过／3 跳／0 红**，31.46 秒，退出码 0（`pg-final3.txt`） |
| 同树复现 | 29.22 秒（`final-sqlite.txt`）、60.01 秒（`final-sqlite2.txt`，与并行线争 CPU，计数同值） | 55.49 秒（`pg-final2.txt`） |
| PostgreSQL 腿单件 | 5 跳（`IS_POSTGRES` 为假） | **5 过**，连续四次同值（0.53／0.39／0.52／0.41 秒） |
| M3 订阅件 | **9 过** | **9 过**（`fallback-final.txt` 的 baseline 格） |

节点数对账：SQLite 279＋8＝287，PostgreSQL 284＋3＝287。8 跳＝5 格 PostgreSQL 专用 ＋ 3 格真实厂商闸门；在 PostgreSQL 上 5 格转为执行，故只剩 3 跳。红-2 的拆分使节点数比 §23 那轮的 286 多 1。

两条终值是在**同一份树**上取的：两次整树跑之前、之后各取一份 `app/*.py` ＋ `tests/*.py` 的 md5 清单（`tree-manifest-1.txt`／`tree-manifest-2.txt`），`diff` 为空＝两腿之间 0 份文件变动。

两处必须交代的过程事实：

1. **一次被并行线污染的读数已作废重取**。本轮曾在共用 `./test.db` 上整树跑出 **20 红**（`sqlite-final3.txt`），全部红形为 `assert 409 == 201` ＋「API key already exists」／「Provider 'mkt3-*' already exists」＝并行执行线同一时刻在同一 SQLite 文件上跑自己的套件（`tests/conftest.py:1` 用相对路径 `./test.db`，两份 pytest 共享同一库），不是产品回归。改用私有库文件重跑＝279 过／0 红；该 20 红读数按无效处理，只留作争用证据。**并行线共库这件事本身是缺口**，登记在 24.8。
2. **一次未落日志的绿读数按未证实处理**。本轮 01:1x 曾得到过 PostgreSQL 整树 284／3 绿（55.55 秒），但汇总时 `/tmp/m3close/` 内无对应日志，且隔离库 `probe_m3red` 已删；因此新建 `probe_m3final` 从零 `alembic upgrade head` 重跑两遍取上表终值，旧那条不作证据引用。

这是该套件**第一次**在部署引擎上整树全绿；此前的 267／276／279 都是 SQLite 单引擎读数。持续集成的后端矩阵已备有 PostgreSQL 档，但远端首跑仍为 0 次（见 24.8）。隔离库实际跑到的迁移头＝**`20261219_017`**（13 张 public 表、`vector` 扩展在册）；并行线的 `20261220_018` 已于 01:17 挪出可执行目录，见 24.7。

### 24.4 反证（本轮 4 份驱动 ＋ 2 格真库对照，全部按预期打红，且全部在终值树上重跑过）

尺子＝仓外派生件 `/tmp/m3close/falsify.py`（配额两格红位，4 格）、`/tmp/m3close/auth-contrast.py`（M3 鉴权与指纹，4 格）、`/tmp/m3close/fallback-contrast.py`（降级出参，双引擎 4 格）、`/tmp/m3close/lv-contrast.py`（摘锁／摘排序，真库 2 格）、`/tmp/m3close/pgdiag.py`（外键插入次序，4 摆法诊断）。每格都另建整份副本、先跑未改动的基线绿，锚点命中数必须为 1，零字节改动记为尺坏而非过，补丁要读盘复测落没落，红位集合与手写期望严格相等才算过；改后终值日志＝`falsify-final.txt`、`auth-final.txt`、`fallback-final.txt`、`admin403-final.txt`，原始首跑日志同目录保留。

| 号 | 被中和的那一处 | 期望红位 | 实测 |
| --- | --- | --- | --- |
| C1 | `tests/test_providers.py` 把请求体写死在替身里 | 该节点红、注册表断言仍绿 | 红＝判据有效 |
| M1 | `app/routes/tasks.py` 流式编码分支不再把提示词交给路由规则 | 拆出的两条都红 | 红＝判据有效 |
| M2 | 流式编码行的准入产品标记改 `None` | 宣告那两条中的第 1 条红 | 红＝判据有效 |
| M2b | 异步编码行的准入产品标记改 `None` | 扣额那两条中的第 2 条红 | 红＝判据有效 |
| A1 | `app/auth.py:40` 管理员密钥不再被租户接口拒绝 | 鉴权那格红（403→401） | 红＝判据有效 |
| A2 | `app/routes/marketplace.py:385` 管理侧清单摘掉 `require_admin` | 同格红 | 红＝判据有效 |
| A3 | `app/routes/marketplace.py:327` 审批人标识落管理员密钥明文 | 指纹那格红，并连带裁决形状那格（`decided_by` 长度不再为 18） | 红＝判据有效（期望集合按此加宽一次，首跑曾因少写一格判为不符） |
| F1-s | `app/marketplace.py:238` 产品缺失时的降级文案改空串（SQLite） | 该节点红 | 红＝判据有效 |
| F1-p | 同一处（PostgreSQL 真库） | 同节点红 | 红＝判据有效＝改写后的用例在两种引擎上都咬得住 |
| L1 | 副本树 `app/routes/tasks.py:80` 摘掉 `with_for_update()`，真 PostgreSQL ＋ 两条线程共用栅栏 | 并发那格红 | 红＝基线 5 过、锚点 1 次命中、只有该节点红（改前形状为 `['admitted','admitted']`＝上限被超发一次） |
| V1 | 副本树 `app/memory.py:357-359` 的 `order_by(余弦距离)` 改按创建时间倒序 | 余弦那格红 | 红＝判据有效＝名次确由向量列决定 |
| D1～D4 | 外键插入次序的四格诊断（非用例反证） | 三格必红、一格必绿 | 与预期同值，见 24.2 红-3 |

两处刻意为之：`with_for_update()` 与 `cosine_distance(embedding)` 在各自文件里都不是唯一串（tasks.py 另有 1 处、memory.py 的 `:316` 最近邻路径另有 1 处），锚点必须带上相邻行才够一次命中——第一次跑就因命中 2 次而判「尺坏」停下，没有硬改。

摘锁对照这一格打破了 §18.11 末行「真机侧不能摘锁，属不可构造对照」的说法——**在隔离真库上可以**；现役容器侧仍不做该对照（不得为反证改动现役）。

### 24.5 §6 M3 行五格判据对账（本轮闭口表）

| 判据格 | 现值 | 出处 |
| --- | --- | --- |
| 建表 | 已定档不变；本轮 PostgreSQL 隔离库整树跑绿只说明约束与用例相容，未新增迁移 | 24.3、§16.2 |
| 四向接口 | 9 个节点在两种引擎均 9 过；含新建／重复申请／两条清单／裁决五类响应 | 24.3 |
| 三条路径读数齐 | 通过／驳回／重复申请三格各自有用例并通过，二次裁决 409 与驳回后重开同格 | `tests/test_marketplace_subscriptions.py:118`、`:157` |
| 管理员密钥打租户接口仍全 403 不回归 | 按依赖树遍历（非按路径形状）枚举当前树的操作面＝**26 个租户域操作、16 条去重路径**：管理员密钥打过去 **非 403 计数 0**；未知租户密钥打过去 **非 401 计数 0**。正向对照＝`/v1/admin/overview`、`/v1/admin/marketplace/subscriptions`、`/v1/admin/model-providers`、`/v1/admin/model-providers/protocols`、`/v1/admin/tenants` 五枚管理端点用同一把管理员密钥均 **200**，排除了「全 403＝鉴权整体坏掉」这种假绿。本轮并行线改过 `app/auth.py` 与 `app/throttle.py`，该读数是改后重取 | `/tmp/m3close/admin403.py` ＋ `admin403-final.txt`（副本树只读探针，私有 SQLite） |
| 反证 | §16.5 的 26 例之外，本轮在改后的树上重取 4 格鉴权／指纹反证（A1～A3 及基线）＋双引擎降级对照 F1-s／F1-p；§16.6 登记的「改动前镜像无路由」偏差不再引用为反证 | 24.4 |

一格口径要说清：那 26 枚之外另有 **33 个操作不以 `get_tenant` 为依赖**，其中管理侧（`/v1/admin/**`、`/v1/models`、`/v1/marketplace/catalog` 等）是在处理函数**体内**调 `require_admin`／`anonymous_catalog`，不落在依赖树里，因此不在 403 分母内；它们的越权判据由 A2 那格反证与 `test_admin_key_stays_out_of_tenant_routes_and_tenant_key_out_of_admin_routes` 用例覆盖。§5 第 121 行当年记的是「23 条全 403」，本轮按操作计为 26 枚，差额来自并行线新增的 `GET/PUT /v1/agents/{id}/model-provider` 之类；口径从「路径」改成「方法×路径」，不是覆盖面缩小。

### 24.6 两处引擎语义分歧（登记，待业主裁）

1. **订阅与产品的引用方向**：`ondelete="CASCADE"` 使「订阅还在、产品已消失」在部署引擎上不可能出现，`app/marketplace.py:238` 的降级文案因此只在 SQLite 侧可能被读到。本轮把它改成引擎无关的直取断言并登记该事实；若期望真机也保留孤儿引用（与 §13.8 第 347 行那条「引用方向需另批决定」呼应），需要改列属性＝属 `app/models.py` 与迁移面，本批 0 动。
2. **余弦距离与长度**：`app/memory.py` 用余弦排序，同向不同长的向量并列。本轮只在用例侧消除并列；若业务上希望「同方向但更短」排在后面，需要换距离算子或加次序键，属检索层设计，另次处理。

### 24.7 与并行执行线的交叠（只登记，不撤对方改动）

- 本轮在并行线 12-20 00:1x～00:3x 新建或改动的三份测试件里落了 8 处编辑：`tests/test_postgres_paths.py`（该件整份为该线新建）2 处、`tests/test_api.py` 2 处、`tests/test_marketplace_subscriptions.py` 1 处 ＋ import 2 行；另在 `tests/test_providers.py`、`tests/test_marketplace_quotas.py` 各 1～3 处修原报两红。全部为测试代码，产品侧 0 行。
- **该件登记的冲突已由业主 12-20 01:1x 五点裁定第 ① 项处置、并行线按裁定落地，本侧只复测确认**：`migrations/versions/20261220_018_usage_event_task_unique.py` 移入未跟踪目录 `migrations/parked/`（文件头自述 PARKED，Alembic 只扫 `migrations/versions/`），`app/models.py` 撤回本批新增的 `uq_usage_events_task` 声明改为就地注释，`charged_product_id` 列声明保留（非约束）。本侧复测＝`ls migrations/versions/ | grep -c 018` 回 **0**、隔离库 `alembic upgrade head` 落 **`20261219_017`**（018 跑不到）。
- 按裁定第 ② 项的口径分层：**代码层保护在册**＝`app/usage.py:101` 写账前取任务行锁、`:104-114` 预检「该任务是否已有账行」、`:141` 使用、`:172-173` 只吞「已落账」这一种 `IntegrityError`；**数据库唯一约束不在册**＝现役库 `pg_indexes` 内 `uq_usage_events_task` 计数 **0**（本轮实读）。两者不得互推，本节的 L1 反证只针对行锁那一道，不证明库层键。
- 裁定第 ① 项那句「实施唯一键前必须先查历史重复非空 `task_id`」本轮由本侧在**现役库**直接复测（只读）＝head `20261219_016`、`usage_events` **10 行**、`task_id` 空 **2 行**、**重复组 0**、无 `uq_usage_events_task`。并行线 00:5x～01:0x 的同名读数与本侧同值。未为验证去重写过任何生产数据。
- `tests/test_postgres_paths.py` 本轮最后一次改动（15451 字节，01:17:59）晚于我的编辑，`test_one_ledger_row_per_task_holds_against_a_redelivery` 现在改为先探 `pg_indexes` 再决定是否验裸重复插入——018 挪出后该腿自动不执行，两引擎整树仍全绿。此改动非我所为，按共写树登记。
- 本轮未读、未改并行线的台账 §21.35／§21.36 与方案件 v41／v42 引用值；引用前请按共写件重读。

### 24.8 未执行与遗留（四类）

- **已落地配置**：测试代码 5 份件／8 处编辑进工作树；一次性库与副本树收尾见 24.9；受控件追加本节。
- **尚未验证**：现役容器未装载本轮任何改动（重建 0 次），现役 api／worker 仍是并行线 12-19 05:5x 批次镜像；持续集成远端首跑 0 次（本批双引擎读数只在本地取）；真并发在**现役**实例上的对锁读数 0 次（L1 只在隔离库）；真实厂商请求 0 次（本轮不触外呼）；为验证去重而写的生产数据 0 条（现役库重复组读数见 24.7，只读取得）。
- **独立问题**：§16.2 那 6 条既存 `alembic check` 漂移读数仍未处理；**测试基建缺口＝`tests/conftest.py:4` 的相对 `./test.db` 让同一仓库上的两份并行 pytest 共用一个库**，本轮已因此作废一次 20 红读数（红形全为 `409 == 201`／「already exists」），并行线同期那次 `278 过／1 红（no such table: tasks）` 的未定位偶发与本缺口同族；改法＝库文件名带进程号或改用独占临时库，属测试基建、待业主点名；`app/throttle.py` 的进程内滑动窗口在多副本部署下的口径（每副本独立计数）本轮未评；`app/execution.py:89-95` 放行 `running` 导致同任务并发仍可多拨一次厂商，需租约／认领令牌才闭合（并行线已登记，本侧未动）。
- **暂不实施**：平台内部 AI 调用成本统计（业主 12-20 00:2x 登记为待设计，六项待定）；广场页面侧「申请」按钮与管理员审批界面（§16.7 起的归属缺口）；`uq_usage_events_task` 数据库约束（018 已 PARKED，恢复需业主对「去重保留最早行」与索引两项分别授权）。
- **版本库写入**：0 次（入口 §4 永久禁止事项），提交由业主本人执行；本轮工作树改动未并入任何提交。

### 24.9 一次性资源收尾（已执行）

隔离库 `probe_m3close`、`probe_m3red`、`probe_m3final` 于本轮末全部 `DROP DATABASE`，`pg_database` 复测非模板库回落到 **2 枚**（`hermes`／`postgres`）。副本树 `/tmp/m3close/red`、`redpg`、`redvec`、`probe403`、`snap`、`lv` 与私有库文件、含连接串的临时件（`pg-url.txt`，0600）随收尾删除；驱动件与原始日志按 §16.5 口径保留在 `/tmp/m3close/`，其中无一条含凭据（已按连接串形状扫过一遍）。

### 24.10 真闭口／假闭口复核（业主 12-20 01:3x 令「确认是真闭口还是假闭口」）

复核＝不去复述 24.5，而是逐格找「绿灯可能是假的」那几条路。结论先给：**判据五格里三格按原口径真闭口，两格按替代口径闭口（原尺不可重取或从未演练），所以只能说「测试层与现役鉴权行为层闭口」，不能说 §6 那一行原样全过。**

| 复核项 | 实测 | 判读 |
| --- | --- | --- |
| 探针是不是恒绿尺 | 把标准错误一并落盘后数请求：`403 Forbidden` **26 行**、`401 Unauthorized` **26 行**、审计事件 `admin_key_tenant_route_rejected` **26 行**，与 `tenant_scoped=26` 同值（`/tmp/m3close/admin403-cert.txt`） | 每枚判据都有真发出去的请求，排除「枚举到 0 条所以全过」这种假绿（首跑正是这一形状，已在 24.4 作废） |
| 判据只在副本树成立？ | **现役真机同判据命中**（只读 GET／一次空体 POST，无写入）：管理员密钥打 `GET /v1/marketplace/subscriptions`＝**403**、`POST /v1/marketplace/subscriptions`＝**403**、`GET /v1/marketplace/offerings`＝**403**；未知租户密钥＝**401**；`GET /v1/admin/marketplace/subscriptions` 与 `/v1/admin/marketplace/quotas`＝**200** 正向对照 | 403 那格不止是工作树读数，现役侧成立；现役 OpenAPI 内 6 条 marketplace 路径在册＝M3 已装载，故本轮「现役未装载」只关乎测试代码，不影响该格 |
| 绿是不是靠削断言换来的 | 逐行对撞 `git diff` 净删的 4 枚 `assert`：两枚 `assert _task_count(world) == 0` 与一枚 `"already holds 1 request(s)"` 被我的改写以**更强**形状取代（`tests/test_marketplace_quotas.py:903`「准入那条开了恰好一行、被拒那条没开行」＋`:908-911` 同串外加在途口径句）；剩一枚 `assert row.task_id is None` 是并行线在 F-1 行为变更下换成方向相反且更硬的 `:473-474`「账行必须点名那枚在途行」 | 无一处因怕红而删判据；四份反证驱动在终值树上重跑仍全按预期打红（24.4），这才是「没削」的正面证据 |
| 反证格用的是业主写的那把尺吗 | **不是。**原格＝「用改动前镜像跑同请求应出现越权读数」。本机 `hermes-oc-api` 只剩 **1 枚**镜像代（11 小时前），改动前镜像不存在，该尺**不可重取**；§16.6 当年那次红对照（现役＝M3 之前镜像，`/v1/admin/marketplace/subscriptions` 回 404）之后镜像被覆盖。本轮替代尺＝源码变异 A1／A2／A3 ＋ 上一条的现役正向对照 | 该格按**替代口径**成立，判据原文口径记「尺已不可得」，不得写成原样通过 |
| 回滚格演没过没 | **0 次。**`migrations/versions/20261219_015_marketplace_subscriptions.py` 与 `20261219_016_quota_policies.py` 各写了 `downgrade()`（体内 5 条／3 条 `op.` 语句），但「表回退＋接口注销」从未在现役或克隆库演练；且现役库现 head＝`20261219_016`、`20261219_017` 待跑，真要退到 015 之下会连带退 016，实际退法未验 | §6 那一行的「回滚」列只算**写了脚本**，不算可执行 |
| 三条路径读数的层次 | 9 枚节点是进程内 `TestClient` ＋ 替身数据（两引擎各 9 过），非真厂商链路；真实厂商请求本轮 **0 次** | 路径形状与状态码闭口，厂商侧不在该格射程（§6 该行也未要求） |

另外两处让"闭口"二字必须限定的事实：持续集成（软件集成流水线）远端首跑 **0 次**，双引擎绿只在本地取；第 2 读的真并发只在隔离库（L1 摘锁对照），现役侧对锁读数 **0 次**。

**因此本轮交付的口径**＝「M3 的申请审批闭环在仓内测试层与现役鉴权行为层闭口；原反证镜像尺因镜像已被覆盖不可重取，改以源码变异＋现役正向对照替代；回滚脚本在册但从未演练」。若业主按原口径验收，反证与回滚两格应记「替代／未执行」，不记 PASS。

### 24.11 回滚格补做（业主 12-20 01:4x 点名「在克隆库演练 015→016→017 的前退，不碰现役库」）

**结论**：前退／后退在克隆库跑通并逐步取原始读数（19 条判据全过、退出码 0）；同时量到两件 §24.10 未有的事实——**回滚对 016／017 新增对象不是无损**、**同一份代码在 015 schema 上以数据库错误失效**。现役库全程只读，演练前后 12 张表行数与迁移版本号逐项同值。

**取数方式**：`pg_dump -U hermes --no-owner --no-privileges` 现役库 → `psql` 灌入一次性库 `probe_rb`；克隆自检＝版本号 `20261219_016`、13 张表、订阅 6／账行 10／任务 29、`vector` 扩展在册；同轮复测现役库未变。迁移命令一律带由 `~/.hermes-oc/deploy.env` 改写主机端口得到的 `DATABASE_URL`，输出里的连接串按 `//***:***@` 屏蔽。

**第一格 前退后退（脚本 `/tmp/m3close/rollback-drill.py`，日志 `rollback-drill.txt`）**

| 步骤 | 命令 | psql 原始读数 |
| --- | --- | --- |
| S0 基线 | 无 | head `20261219_016`；quota_policies 在册；usage_events 无 `charged_product_id` 列；未涉及表计数见下 |
| S1 后退 | `alembic downgrade 20261219_015` | head `20261219_015`；`quota_policies` 表计数 0；`marketplace_subscriptions` 仍 6 行 |
| S2 前进 | `alembic upgrade 20261219_016` | head `20261219_016`；表重建，`pg_constraint` 8 条、`pg_indexes` 4 枚 |
| S3 前进 | `alembic upgrade head` | head `20261219_017`；列在册且 `is_nullable/column_default` 读数 `YES/NULL`；账行仍 10 |
| S4 再后退 | `alembic downgrade 20261219_015`（穿 016） | head `20261219_015`；列与表均不在册；账行仍 10 |
| S5 再前进 | `alembic upgrade head` | head `20261219_017`；未涉及 9 张表计数与 S0 逐键相等 |

S0 与 S5 同一份计数＝agents 16／file_assets 0／memory_entries 2／memory_sessions 4／model_products 1／model_providers 6／product_publications 1／tasks 29／tenants 15。

读数口径更正（本节自报）：脚本里 S1「quota_policies dropped」、S4「charged_product_id gone」「quota_policies gone」三行的**「读数」列是手写的期望标签**，判据本身由 psql 的表／列计数谓词求值＝非二次取数。随后第二格以纯计数独立复量到同结果（`quota_policies tables=0`、`charged_product_id columns=0`）＝第二把尺，故该三格不算只有一把尺。

**第二格 回滚带走什么（`/tmp/m3close/rollback-loss.py`，日志 `rollback-loss.txt`）**

在克隆的 `20261219_017` 上种两样业务数据：配额策略 1 行（`day/7/999/NULL`，指向克隆内既有租户与产品）、账行归因 1 枚（`charged_product_id = 7688fa34-82b9-44b2-9a73-bf3b3caf91d6`）。退到 `20261219_015` 后两者随对象消失；再上回 `20261219_017` 后：配额行数 **0**、该账行归因 **NULL**、账行本身仍 **10** 条。即**重跑迁移只重建空对象，不还原数据**。现役库今天还没有这两样（配额 0 行、无该列），所以这条损失从 017 跑完、开始写归因之后才成立。

**第三格 代码与旧 schema 不配套（`/tmp/m3close/rollback-code-paths.py`，日志 `rollback-code-paths.txt`）**

同一份未改代码（工作树，产品代码本轮 0 行改动）在两代 schema 上的对照，全部打克隆库：

| 观测点 | schema `20261219_017` | schema `20261219_015` |
| --- | --- | --- |
| 管理端配额列表 `GET /v1/admin/marketplace/quotas`（进程内 `TestClient`） | 200，返回空列表 | 抛 `ProgrammingError (psycopg.errors.UndefinedTable) relation "quota_policies" does not exist` |
| 窗口汇总 `usage_in_window()`（`app/marketplace.py:409`） | 正常返回 8 个键 | 抛 `ProgrammingError (psycopg.errors.UndefinedColumn) column usage_events.charged_product_id does not exist`（取自 `app/marketplace.py:432` 的 coalesce） |
| `QuotaPolicy` 查询 | 0 行 | 抛同 `UndefinedTable` |
| 租户接口 `GET /v1/marketplace/offerings`（未知密钥） | 401 | 401（鉴权在任何数据库查询之前，不受 schema 影响） |

⇒ **§6 那一行的「表回退＋接口注销」必须成对**：只退 schema 而不撤路由与模型声明，现役接口会以数据库错误（HTTP 500）失效，不是干净回到旧功能。口径边界＝以上为进程内调用打克隆库，非现役容器；`UsageEvent` 的其它读取点按列投影（`app/usage.py:112`、`app/marketplace.py:435-444`），故不受该列缺失影响——此句按列投影写法判定，未逐枚验。

**对 §24.10 的更正（只增不回改）**：§24.10 表内「回滚格演没过没＝**0 次**」自本节起读作「**克隆库已演练三格（前退后退、损失量、代码不配套），现役容器与现役库仍 0 次**」。回滚列的可执行性在克隆层闭合；本节**不构成生产回滚授权**，也不改变业主「不建议现在进入生产部署」的既定口径。

**一次性资源收尾（已执行，12-20 01:48）**：`DROP DATABASE probe_rb` 返回 `DROP DATABASE`；含现役数据副本的 `/tmp/m3close/probe_rb.dump` 与演练期临时目录已删，`test -e` 复测为不存在；`pg_database` 非模板库计数 **2**（`postgres`、`hermes`）。现役库演练前后逐项同值＝head `20261219_016`、subs 6、quota 0、usage 10、tasks 29、tenants 15、products 1、providers 6、mem 2、sess 4、agents 16、pubs 1、files 0；本轮未向现役库写入任何一行。

### 24.12 M3 真／假闭口复核第二轮（业主 12-20 01:5x 令「回滚格补完了，照 §24.10 那套查法重新判一次」）

**本轮口径**：§24.10 的六路查法逐路重取现值，另加一路「绿灯是否仍描述当前树」——这是 §24.10 没查的一路，而它恰好命中。

**新增第 0 路（树一致性）＝命中一处必须改口径的地方**

`tests/conftest.py` 在 §24.3 两腿读数之后被并行线改过：清单 `tree-manifest-1/2.txt` 记 `49b6ce8e629aec2098bfffba22e4f402`，01:52 现树为 `74b7a04fe20e0e53165f068aaf17ac10`（＝12-20 01:4x 会话隔离缺省测试库那次）。`app/*.py` 全部 21 枚未变。**因此 §24.3 那两枚双引擎终值不再描述当前树**，只作历史读数保留。现树重取（同刻配对清单 `tree-manifest-4/6/7.txt` 三份全等）＝SQLite 私有库 **279 过／8 跳／0 红／rc 0（29.75 s）**、PostgreSQL 隔离库 `probe_m3now`（`alembic upgrade head` → `20261219_017`、13 表、`plpgsql,vector`）**284 过／3 跳／0 红／rc 0（31.95 s）**。绿灯仍成立，但引用值须换成本轮这组。

**第 1 路 探针非恒绿＝已证，且比 §24.10 多一把尺**

同尺行数复现（工作树）：`tenant_scoped=26`、`403 Forbidden` 26 行、`401 Unauthorized` 26 行、审计事件 26 行。新增的第二把尺是**源码变异**：副本树 `app/auth.py` 把 `if _is_admin_key(credentials):` 改为 `if False and _is_admin_key(credentials):`（锚点命中 1 次、落盘复测为真），同探针读数 `admin_key_on_tenant_routes_not_403=26`（判红），未知密钥侧仍 `not_401=0`；未变异基线在同副本树先跑＝`not_403=0`（尺能绿）。日志 `/tmp/m3close/admin403-mutant.txt`。

**第 2 路 现役真机同判据＝行为成立，但取证对象是旧代码代**

现役 `127.0.0.1:18801` 现取：管理密钥 `GET /v1/marketplace/offerings` **403**、`GET /v1/marketplace/subscriptions` **403**、`POST /v1/marketplace/subscriptions` **403**（正文点名 "Administrator key cannot act as a tenant key"）、`GET /v1/admin/marketplace/quotas` **200**、`GET /v1/admin/marketplace/subscriptions` **200**；未知密钥两处 **401**。`GET /v1/marketplace/catalog` 管理密钥 **200** 不是缺口：该路由 `@public_router.get("/catalog")` 只依赖 `get_db`（现役镜像与工作树同形），本就不在 26 的分母内——§24.10 未记此格，本轮登记为设计。

必须同时记下的限制＝现役镜像 `/app/app/auth.py` 为 `c5c9c6ba22ed64a2e72688729a50bc86`，工作树为 `b47837f6f712ef6652ceee9a55f40893`；`app/routes/marketplace.py` 同样不同（`0fab6d35…` 对 `86b46e89…`）。**现役读数证明的是"现役这一代也守该边界"，不证明本轮树的装载**（现役装载仍 0 次）。

**第 3 路 有无削断言变绿＝无**

对 HEAD `0046f4c` 的 `tests/` 差异＝增 830 行／删 32 行，其中删除的 `assert` 语句 **9 枚**，逐枚追落点：3 枚「订阅在产品行消失后的降级读数」改走 `subscription_entry(row, None)` 直取后仍在 `tests/test_marketplace_subscriptions.py:435` 与 `:452` 在册；4 枚 `_task_count(world) == 0` 仍在 `tests/test_marketplace_quotas.py:308/:325/:362` 等处在册；2 枚属 F-1 行为方向变更（流式答复现在确有任务行），换成方向相反的硬断言 `assert row.task_id == task.id`，所在函数已改名 `test_a_streamed_answer_books_one_row_under_a_task_row_of_its_own`（`tests/test_marketplace_quotas.py:447`），函数名与正文一致、无自相矛盾标题。

**第 4 路 改前原尺是否仍可构造＝降级项部分解除**

改动前 Docker 镜像仍只剩一代，原尺**不可重取**（§24.10 那条限制不变）。但本轮找到可构造的替代物＝**改前源码树**：`git archive HEAD`（仓库只读）导出 `0046f4c` 到 `/tmp/m3close/headcopy`，先补建表（`import app.main` 之后再 `Base.metadata.create_all`；首版探针在导入模型前建表得到 0 张表、把未知密钥那 26 格打成 500，属我方载体缺陷，已在同轮以正确次序重取）后同尺跑＝`tenant_scoped=26 admin_scoped=0 other=33`、`not_403=0`、`not_401=0`，与工作树**逐值相同**。副产品两条：403 边界的引入提交由 `git log -S` 定为 **18c1e70**，且 `18c1e70` 是 HEAD 祖先（`git merge-base --is-ancestor` 返回 0）⇒ 该判据是**版本库内既有行为**，本轮工作树未新增也未削弱它；表述应为「既有边界＋本轮在同判据下全树重取绿」，不得写成「本轮修出了该边界」。

**第 5 路 回滚是否演练＝克隆层闭合，现役层仍 0 次**

见 §24.11 三格（往返 19 判据、损失量、代码与旧 schema 不配套）。§24.10 的「0 次」自 §24.11 起读作「克隆库已演练，现役容器与现役库仍 0 次」。

**第 6 路 读数是替身还是真链路＝未变**

26 格鉴权与 9 枚接口节点仍是进程内 `TestClient`；本轮真实厂商请求 **0 次**；真并发对照只在隔离库（L1 摘锁）。

**总判：真闭口，但闭口面比 §6 原行窄，且比 §24.10 多两处限定**

- 闭合三处＝**仓内测试层**（现树双引擎 279／284 全绿＋四份反证＋源码变异红对照）、**现役鉴权行为层**（403／401／200 同判据现取）、**克隆库回滚层**（前退后退＋损失量已量）。
- 未闭合三处＝现役装载 0 次（现镜像两份件 md5 与工作树不同）、真厂商链路 0 次、持续集成远端首跑 0 次。
- 两处限定＝① 原「改动前镜像」尺不可重取，改由改前源码树＋变异尺承担；② 403 边界源自已提交的 18c1e70，属既有行为而非本轮交付。
- 与 §24.10 相比唯一**降级**＝树一致性查出让旧终值须改口径；唯一**升级**＝反证格从「替代口径」变成「可构造红对照」，回滚格从 0 次变成三格。

若业主按 §6 原行验收，本轮建议记法＝「测试层与行为层闭口 PASS（现树重取）；回滚格克隆层 PASS、现役层 NOT EXECUTED；反证格以源码变异替代原镜像尺；真实链路与持续集成 NOT EXECUTED」。

### 24.13 M3 最终闭口结论（业主 12-20 01:5x 令「按 §24.12 出结论：既有行为和本轮交付分开列，未闭合三项各写清缺什么前置」）

**总结论**：M3 的 §6 判据两格（通过／驳回／重复申请三条路径读数齐、管理员密钥打租户接口全 403 不回归）＋反证要求＋回滚要求，在**仓内测试层、现役鉴权行为层、克隆库回滚层**三处成立，判 **PASS（闭口）**；同时必须记两条限定——**该闭口所依赖的鉴权边界与三条路径用例本身是版本库既有行为，不是本轮交付**；**反证要求按原口径（改动前镜像）不可重取，改由改前源码树＋源码变异承担**。第 2 读（§21 流式并发不突破配额）同样闭口，取证＝隔离库双线程栅栏＋摘锁变异红对照（§24.4）。

#### 24.13.1 既有行为（已在 `0046f4c` 及更早提交内，本轮未新增也未削弱）

管理员密钥打租户接口 403 的拒绝分支由 **18c1e70** 引入（`git log -S"Administrator key cannot act as a tenant key"`，且该提交是 HEAD 的祖先，`git merge-base --is-ancestor` 返回 0），恒定时间比较 `secrets.compare_digest` 同样已在 `HEAD:app/auth.py` 在册。M3 判据文件 `tests/test_marketplace_subscriptions.py` 在 HEAD 已是 **9 个用例**、与现树同数，三条路径（`test_approve_path_records_decider_and_refuses_a_second_decision`／`test_reject_path_then_reapplication_reopens_the_same_row` 加同件的重复申请格）与越权格（`test_admin_key_stays_out_of_tenant_routes_and_tenant_key_out_of_admin_routes`）均在版本库内；`migrations/versions/` 到 `20261219_016` 已提交，生产库现 head 亦为 `20261219_016`。现役容器是这一代的镜像，本轮现役读数（403／401／200）因此属既有行为复核，而非新行为验收。

#### 24.13.2 本轮交付（仅在工作树，未提交、未装载）

计量侧：迁移件 `migrations/versions/20261219_017_usage_charged_product.py` 未入库（`git status` 为 `??`，HEAD 的 `app/usage.py` 内 `with_for_update`／`charged_product_id` 命中 **0**）；写账前取任务行锁的 `_lock_call_row()` 与归因写入点 `app/usage.py:217`、`018` 迁入 `migrations/parked/`、`app/models.py` 唯一索引撤回、新建 `app/throttle.py`（HEAD 内 0 份）、`TRUST_FORWARDED_FOR` 取最后一个非空值与示例件改 `$remote_addr`、CI 双引擎矩阵（工作树 `.github/workflows/ci.yml:15-58`）。取证侧：§24.3／§24.12 的现树双引擎终值 **279 过／8 跳** 与 **284 过／3 跳**（本轮唯一的产品代码改动面＝0 行，测试侧 5 份件 8 处）、四份反证、源码变异红对照、§24.11 回滚三格。

#### 24.13.3 未闭合三项与各自缺的前置

| 未闭合项 | 缺的前置（逐条，可核对） | 谁供 |
| --- | --- | --- |
| 现役装载 0 次 | ① 业主点名的合并重建授权，口径固定＝项目名 `hermes-oc` ＋ 主 `docker-compose.yml` 与 `deploy/docker-compose.agent2.example.yml` 两份同带 ＋ 仓外 `~/.hermes-oc/deploy.env` ＋ 清华镜像构建参数；② 装载前须先裁「`20261219_017` 是否随装载执行」——生产迁移是独立一道授权，现役库现 head `20261219_016`、无 `charged_product_id` 列；③ 装载后现测项＝现役与宿主 `app/*.py` 的**逐文件摘要差**（本轮实测 10 份不等、宿主另多 1 份 `app/throttle.py`，现役侧 0 份）、四枚鉴权键（现役 UNSET）、三道闸（现役 `SecurityOpt=<no value>`／`Memory=0`／`PidsLimit=<no value>`／`NanoCpus=0`）、`TRUST_FORWARDED_FOR` 生效值 | 业主点名，AI 取数 |
| 真厂商链路 0 次 | ① 厂商 Token 投递（本轮 0 次投递，属业主侧物料）；② 容器出网可达——12-18 实测容器内 `api.openai.com` 被域名污染解析到 Facebook 段，须先给可达出口或改走已验证线路；③ 三条路径目前跑在替身数据上，真链路要把替身租户／产品换成真实接线；④ `Messages` 协议与「按能力拒绝」两格从未真打，属独立缺口，不能由本轮替身绿代替 | 业主投递并点名 |
| CI 远端首跑 0 次 | ① 版本库写入授权——本地领先 `origin/hermes-opencode` **4 个提交**，双引擎矩阵只在工作树，远端那份 `ci.yml` 无 `matrix.db`／`pgvector` 服务；② **修正旧说法**：远端树 `d75e8e1` 确实含 `.github/workflows/ci.yml` 与 `image.yml`（此前「远端树内 .github/ 0 命中」不成立），所以缺口不是"工作流不存在"而是"矩阵版未推送＋运行历史未取到"；③ 运行历史通道本轮返 HTTP 401（本机 GitHub 凭据失效），需业主侧重建认证或本人查看；④ 托管运行器上 `pgvector/pgvector:pg16` 拉取与 sqlite 档显式 `./test.db` 的可用性未验 | 业主授权推送 |

#### 24.13.4 与 §24.10 的差异（一次说清，避免两版并存）

§24.10 的降级项两处：反证格**由替代口径升为可构造红对照**（改前源码树＋源码变异）；回滚格**由 0 次升为克隆库三格**。§24.10 未有的新事实三条：树一致性查出让 01:1x 的双引擎终值改口径为历史读数（现树值＝279／284）、403 边界属既有行为（引入提交 18c1e70）、`GET /v1/marketplace/catalog` 对管理密钥 200 属设计而非缺口。§24.10 的两条限制不变＝原「改动前镜像」尺仍不可重取、真实链路与持续集成仍 NOT EXECUTED。

**放行边界**：本节只是对既有读数的归位与判词，**不构成**生产装载、生产迁移、版本库写入、真实厂商请求的任何授权。

**24.13.3 CI 行同轮自纠**：上面那句「此前『远端树内 .github/ 0 命中』不成立」措辞不准确，正确事实是**读数过期而非读错**——12-19 06:0x 那次测量时 `origin/hermes-opencode` 指向 `ee98bd6`（12-17 提交，其树内 `.github` 命中 0），结论当时成立；`git reflog show origin/hermes-opencode` 显示 **12-19 08:16:23 一次 `update by push`** 把该引线换到 `d75e8e1`（12-19 08:03 提交，树内含 `ci.yml` 与 `image.yml`）。⇒ 远端推送在 12-19 08:16 已发生过一次（非 0 次），CI 行的真缺口收敛为三条＝双引擎矩阵版仍在工作树未推、运行历史通道返 401 取不到记录、托管运行器的 pgvector 拉取未验。


## 25 M4 复核闭口轮（业主 12-20 02:1x 令＝「模型广场需求 M3 PASS（闭口） 开始M4」）

采集时刻＝12-20 02:15～02:5x（本机 `date` 对读，全部原始件落 `/tmp/m4close/`）。授权口径＝§6 的 M4 行「本批需要的新授权」写「同上」，指向 M1 那格＝数据库迁移（先只在本机隔离库）＋测试编写与执行；业主点名「开始M4」即按该行射程点名。本轮**不新增产品代码、不新建测试文件、不新增用例节点**，只重取证据并出判词；原因见 §25.1。

业主 12-20 01:1x 执行边界六条逐条遵守，本轮实测读数＝版本库写入 **0 次**（HEAD 仍 `0046f4c`）、生产迁移 **0 次**（生产库首尾同 head `20261219_016`）、现役容器重建 **0 次**、生产数据写入 **0 次**（现役只读探针前后表数全等＝`read_only_holds=True`；库内改动只发生在三枚克隆／隔离库，收尾已删净）、真实厂商请求 **0 次**、测试范围未扩（跑的是既有节点，两份反证驱动在 `/tmp` 副本树上跑）。

### 25.1 本轮性质：为什么是重取证据而不是继续实施

M4 已有两轮＝§17 落地轮（工作树 10 份、隔离库 19 门、变异 15 例）＋§18 闭口轮（业主 Close 表八行：生产升 015＋016、合并重建、真机 403／202／上限调 0 全拦／删行全通／6 发并发／单价冻结／失败不扣额／降级只记一行）。这两轮的读数全部打在 `0046f4c` 那一代上。此后 §19～§23 与 12-20 的三批修复又把工作树改了 **43** 项（`git status --porcelain` 全集计数，其中 M4 六份主体件全在改动集内），所以旧读数不再描述当前树——照 §24.10 的「第 0 路」查法，这一条本身就足以让「闭口」二字失效。本轮因此只做三件事：现树重取双引擎读数、把 §18.11 仍 0 读数且本轮前置可满足的格子（回滚格的真库形状、真并发那把尺）补齐、按 §24.10 六路查法重判 M4。

### 25.2 第 0 路：读数是否仍描述当前树

- 三次抓取 `app/*.py app/routes/*.py tests/*.py` 共 50 份文件的 md5 清单（`tree-manifest-1/2/3.txt`）＝**两两无漂移**，即 SQLite 腿、Postgres 腿、变异轮、真并发轮打的是同一棵树。
- 宿主工作树 vs 提交 `0046f4c` 的六份 M4 主体件逐枚不等（`app/marketplace.py` `ad1eed55b259e926` vs `a19bfd665decace1`；`app/models.py` `2c6b99f757e80fc1` vs `60c22b19fd579f2f`；`app/usage.py` `7e599ef468569ae3` vs `1dd86d74900dd4fa`；`app/routes/tasks.py` `2fccc633700e5854` vs `3769b0e0546dcf83`；`app/config.py` `6821dbee91f38598` vs `e06368b975086b0a`；`app/routes/marketplace.py` `86b46e896e48921c` vs `0fab6d35a48f3b3c`）。
- 现役容器（api `40f938acace9`／worker `76b0f6691657`）内 `/app/app/` 三枚抽检值与 **`0046f4c` 的 blob 逐枚同值**，且容器迁移目录只到 `20261219_016`、`charged_product_id` 在三份件内 **0 命中**＝现役跑的是提交代，不是工作树代。⇒ 本轮所有现役侧读数只证 `0046f4c` 那一代；工作树这一代的现役读数 **0 次**（前置见 §25.9）。

### 25.3 双引擎全套现值（12-20 02:2x 实跑）

SQLite 腿＝**279 过／8 跳／0 红／退出码 0／36.32 秒**（`/tmp/m4close/pytest-sqlite-full.txt`）；Postgres 腿＝**284 过／3 跳／0 红／退出码 0／63.08 秒**（`pytest-pg-full.txt`，一次性库 `probe_m4now`，head `20261219_017`／13 张表／Postgres 16.16／带 `vector` 扩展）。M4 主体件单跑＝**35 过／9.08 秒**（`quotas-single.txt`）；`tests/test_marketplace_quotas.py`＋`tests/test_marketplace_subscriptions.py` 两件的未改动副本基线＝**44 过／10.18 秒**（§25.5 的 B0 行）。§18 记录的 254 过是 `0046f4c` 代的历史值，不作现值引用。

### 25.4 §6 的 M4 行五格对账

| 格 | §6 原文要求 | 本轮实测读数 | 判读 |
| --- | --- | --- | --- |
| 判据 | 超限返回点名上限与当前读数的 429，未超限不受影响 | 仓内主格 `test_the_request_ceiling_refuses_with_the_limit_and_the_current_reading` 在册通过；克隆真库形状＝种一枚 `max_requests=0` 后判定 429，文案点名表名／行 id／列名／上限／产品／租户／窗口／已用量（`rollback-cell2.txt` D 行）；Postgres 真并发取到的实际拒绝串含「0 booked in usage_events + 2 task(s) still queued or running」（§25.6） | 真闭口：三载体（替身库／克隆库／隔离 PG）同形状命中，且文案要素齐 |
| 反证 | 上限调 0 必须全拦、调回必须全通；两档同值＝尺恒真，判红 | 仓内 `test_a_ceiling_of_zero_blocks_every_call_and_removing_it_restores_them` 在册；克隆库两档＝**429 全拦**（D）→ **清表后 allow**（F）＝不同值；变异 K2 把 0 读成不限 → **3 枚节点红**；真并发 2 vs 6（§25.6）＝第三把可判红尺 | 真闭口，且本轮多了一把原口径没有的 PG 并发尺 |
| 回滚 | 清空策略表即恒放行 | 见 §25.7：克隆库 E→F＝清表恒放行；再往下降级把表删掉→判定 `ProgrammingError`／`UndefinedTable`；重新升回 head→放行恢复 | 真闭口（§17.7 第 3 项登记的「只在替身库与用例层验证」已补到真库形状）；同时新增硬事实＝删表与摘闸门必须成对 |
| 现役同判据 | 真机读数 | 只读探针六格全 MATCH＋表数首尾全等（§25.8）；现役 `quota_policies` **0 行**⇒闸门在册但恒放行；本轮无现役写读（生产数据写入属禁） | 部分：现役侧只到「路由在册＋鉴权形状＋空表放行」三格；`0046f4c` 代的 §18 真机八行仍是既有行为，工作树这一代 0 次 |
| 树一致性 | §24.10 第 0 路 | 三清单无漂移；宿主≠提交代≠现役三代并存（§25.2） | 本轮读数只归属工作树这一代 |

### 25.5 行为变异尺（现树重跑，含驱动标签自纠）

9 例（`/tmp/m4close/mutation2.txt`，终行 `verdict=ALL VALID`；均在 rsync 副本上跑，锚点计数逐例 `applied(1)` 并回读确认补丁落位）：

| 例 | 改法 | 结果 | 红数 |
| --- | --- | --- | --- |
| K1 | `if value >= limit:` → `>` | 预期红 | **14 红**／30 过 |
| K2 | 把 `limit is None` 之外的 0 读成不限 | 预期红 | **3 红**／41 过 |
| K3 | 配额行整批忽略（`for policy in []`） | 预期红 | **15 红**／29 过 |
| K4 | 忽略闸门开关短路 | 预期红 | **1 红**＝恰为关闸对照节点 |
| K5 | 日窗读成月窗 | 预期红 | **1 红**＝恰为日／月边界节点 |
| K6 | 流式入口的租户行锁摘掉 | 套件内预期绿 | 0 红（SQLite 丢 locking clause，该格由 §25.6 的 PG 尺打红） |
| K7 | 异步入队口的租户行锁摘掉 | 套件内预期绿 | 0 红（同上；PG 尺＝6 发全放） |
| C1 | 只改一句文档字符串（对照） | 控制绿 | 0 红／44 过 |
| B0 | 未改动副本（分母） | 基线绿 | 0 红／44 过 |

**过程缺陷申报（不自掩）**：首跑日志 `/tmp/m4close/mutation.txt` 终行是 `verdict=INVALID ['K6_stream_lock_removed']`——那是我自己的驱动 `mutate.py` 把两例「预期绿」的判据写反（对 allow_green 例要求 rc≠0），K6 与 C1 的 rc／失败数原始读数没错，是标签错。已把判据改成显式三档 `expect`（red／green-carried-elsewhere／baseline／control）后重跑，得到上表。首跑件保留未改，供对撞。

### 25.6 真并发尺（Postgres，非替身并发）

`race-pg.py` 六线程屏障同发，走路由自己的准入函数 `_admit_task_call`，并在同事务插 task 行；上限 2、6 发（`race-pg.txt`）：

- 现树（未改动副本 `mut/B0_baseline`，库 `probe_m4race`）＝**admitted=2／denied=4／errors=0／task_rows=2**，四条拒绝全是 429；
- 副本删掉 `app/routes/tasks.py:80` 那枚 `with_for_update()`（库 `probe_m4race2`）＝**admitted=6／denied=0／task_rows=6**＝明显超发。

两档不同值＝这把尺能判红，不是恒真；同时证明两处入队锁（异步口 :80 与流式口 :106）在真实 PG 上是承重件，而套件在 SQLite 下看不见它们的缺席（K6／K7 绿）。实测 429 文案＝`quota exceeded: quota_policies row '…' caps max_requests at 2 request(s) for product 'm4race-product' ('race') used by tenant 'm4race-tenant', and the day window 2026-12-20 00:00 to 2026-12-21 00:00 … already holds 2 request(s) (0 booked in usage_events + 2 task(s) still queued or running)`。两枚隔离库收尾已删。

### 25.7 回滚格：克隆库两段（含第一段的两处自纠）

第一段 `rollback-cell.py`（`rollback-cell.txt`）＝pg_dump 生产库 → 克隆 `probe_m4rb` → `alembic upgrade head`（016→017，rc 0）→ 种 `max_requests=0` → **D 429** → 清表 → **F allow** ⇒ §6 回滚格在生产数据形状上成立。但该件有两处缺陷使「删表」那格读数无效：① `quota_policies_tables=1` 那句的取值发生在降级动作**之前**（f-string 求值顺序），是过期读数不是证据；② 判定片段里带了 `Base.metadata.create_all`，会把降级删掉的表重建（`app/` 内 `create_all` **0 命中**，纯我探针自带），于是 H 行读到 allow＝被自家探针掩盖。

第二段 `rollback-cell2.py`（`rollback-cell2.txt`，去掉 create_all＋改取值次序）＝A 克隆 head 016／表存在 1／0 行 → B 升 017 表存在 1 → C 种 0 上限 → D 429 点名 `m4rb2-zero` → E 清表 → **F allow** → G 降级 `20261219_015` rc 0 且**表存在=0（真删）** → **H 判定 RAISED** → I 重新升 head 表存在 1 → **J allow 恢复**。错误复名件 `error-name.py`＝`sqlalchemy.exc.ProgrammingError` ← `psycopg.errors.UndefinedTable: relation "quota_policies" does not exist`。

⇒ 结论口径：「清空策略表」＝恒放行（§6 原格成立）；「删表但不摘闸门」＝每一次被闸门的调用都抛数据库错误。§6 把「删表」与「摘路由」配成一对，本轮由真库降级取证为**硬要求**，不再是建议。三枚克隆库（`probe_m4rb`／`probe_m4rb2`／`probe_m4err`）与三份 dump 全部删净，生产库首尾同读数（head `20261219_016`／quota 0 行／subs 6／ledger 10／tasks 29）。

### 25.8 现役只读探针（12-20 02:3x，`live-readonly.txt`）

表数首尾全等＝`read_only_holds=True`（`before=after={'quota_policies': 0, 'marketplace_subscriptions': 6, 'usage_events': 10, 'tasks': 29, 'model_providers': 6, 'agents': 16}`）；现役 OpenAPI 内配额路径只有 `/v1/admin/marketplace/quotas`，用量路径 **0 条**；六格状态＝管理密钥 200（`rows=0`）／租户密钥 401／无密钥 401／未知密钥 401／管理密钥打公共目录 200／租户打 `/v1/marketplace/usage` 404。

**探针预期自纠**：驱动首跑把「租户密钥打管理配额口」的期望写成 403，实际与设计都是 **401**（`Admin API key required`，与 `test_the_admin_quota_routes_refuse_tenant_and_anonymous_callers` 同口径）。属我预期写错，非代码缺陷；已改件并按 401 重跑（上表即改后读数）。另：目录格那句 `unparsable=Unterminated string` 是探针按长度截体的产物，该格判定只看状态码 200。

### 25.9 装载次序前置（本轮新事实）

`sequencing.py`＝工作树代码打在 head `20261219_016` 的生产克隆上：`usage_in_window` 与 `evaluate_call_gate` 均抛 `psycopg.errors.UndefinedColumn: column usage_events.charged_product_id does not exist`（B 行）；把克隆升到 head `20261219_017` 后同一段判定＝allow 且用量读数 `{'requests': 0, 'total_tokens': 0, 'cost_minor_units': 0}`（D 行）。⇒ **「装载工作树」与「生产迁移 017」不是可拆两步**：先重建后升库会让现役每一次配额读炸掉。这条改写了 §18.3／§19.7 里「合并重建」的隐含次序——本批两步各 0 次，解除条件＝业主点名生产迁移＋容器重建。

### 25.10 照 §24.10 六路查法复判 M4

| 复核项 | 本轮实测 | 判读 |
| --- | --- | --- |
| 第 0 路：读数描述当前树？ | 三清单无漂移；但现役＝`0046f4c` 代、工作树未装载（§25.2） | 通过（前提是把现役读数另列，本轮已分列） |
| 判据格是否真打？ | 三种载体各发过真请求／真判定，429 文案要素逐条对撞（§25.4） | 通过 |
| 反证格能否判红？ | 5 例行为变异红 14／3／15／1／1＋PG 并发 2 vs 6＋克隆库两档不同值 | 通过（恒真尺已排除） |
| 回滚格演过没？ | 克隆库三格：清表放行／删表炸／升回恢复（§25.7） | 通过（§18.11 的 0 次已补，且真库降级） |
| 绿是不是靠削断言？ | 本轮 `tests/` **0 行改动**；未改动副本基线 44 过＝分母未被动 | 通过 |
| 绿只证替身？ | 是，且分两层：仓内＝进程内 TestClient＋替身数据；真并发＝隔离 PG 真库；现役＝只读 GET | 该格按 §6 射程成立，厂商链路不在该行要求内 |

### 25.11 M4 判词（真闭口／假闭口）

**判词＝§6 的 M4 行三格（判据／反证／回滚）在「工作树这一代」是真闭口**；整行不升「已可达并验证＝是」，因为现役侧只有 `0046f4c` 代读数、工作树这一代的现役读数 0 次，且 §18.11 四格仍 0 读数（见 §25.12）。本轮把「回滚格」由替身库补到生产克隆的真库降级、把「并发不超发」由同轮补测升级为可判红对照，这是相对 §18 的净新增。

- **既有行为**（`0046f4c` 及更早已在册、本轮未新增也未削弱）：`quota_policies` 表与 5 条 CHECK＋唯一键；管理侧配额三面；三处入队闸门（异步／流式／降级腿共用的判定层）；429 点名文案；`MARKETPLACE_GATE_ENABLED` 开关；§18 的真机八行读数（未订阅 403／放行 202→succeeded／上限调 0 全拦／删行全通／6 发并发不超发／单价冻结／失败不扣额／降级只记一行）。
- **本轮交付**（只作证据与登记，产品代码 0 行、测试代码 0 行、版本库 0 次）：双引擎现树终值 279／284；9 例变异尺＋驱动判据自纠；PG 真并发 2 vs 6 锁承重取证；克隆库回滚三格＋错误复名；现役只读六格＋探针预期更正；装载次序前置（017 必须先于重建）。

### 25.12 未闭合项与各自前置（四类归位，裁定时点 12-20 02:5x）

- **尚未验证（四格，各缺一条硬前置）**：① 成本与 Token 两种窗口的**真机**读数——缺「生产库升 017＋现役装载工作树＋一条带金额的真账行」，且真实厂商请求属禁；② `Messages` 协议的配额路径——缺一次真实 Messages 调用（厂商请求点名）或在仓内新增替身用例（测试编写点名）；③ 同步入口成功腿的现役读数——缺现役装载后的同步真机调用（12-19 的 19 次提交全为异步）；④ 现役关闸对照——缺把 `MARKETPLACE_GATE_ENABLED` 在生产置假（改生产配置＋重建容器）。四格本批各 0 次，不得写成已通过。
- **后续阶段事项**：§6 的 M5 行（用量看板＋`metrics` 计数器，且按 §25.9 需先升 017）；§6 的 M6 行（现役装载与端到端复测）；一次把 M4 工作树并入版本库的提交。
- **独立问题**：§4.3 第 116／119 行两枚用量接口在 §6 无批次行认领，现役 OpenAPI 复测仍是 **0 条 usage 路径**（§25.8）；配额管理区前端 0 份件（`web/src` 内 grep `quota` **0 命中**）；`alembic check` 既存 6 条漂移读数与本行无关。
- **暂不实施**：编码（OpenCode 运行时）任务的配额计量（§6 M4 口径只计模型调用，12-19 已登记）。

### 25.13 放行边界与清理

本节只是证据归位与判词，**不构成**生产迁移、现役容器重建、版本库写入、生产数据写入、真实厂商请求的任何授权；§9 的 M4 行正文不回改，本节的现值以 §25.4／§25.11 为准（同 §24 的处理方式）。取证件全部落 `/tmp/m4close/`（脚本＋原始日志，副本树只留真并发腿用到的两份）；三枚克隆库与 `probe_m4now`／`probe_m4race`／`probe_m4race2` 已删，删后 `pg_database` 非模板库＝**2 枚**（`hermes`／`postgres`），生产库读数首尾同值（§25.7／§25.8）。

## 26 M5 轮（业主 12-20 03:0x 令＝「继续M5」）

射程按 §6 第 173 行的 M5 行界定＝管理侧用量看板（接口＋前端区）与 `metrics` 端点补两枚计数器；M6（现役装载与端到端复测）不在本轮。批次授权来源＝§6 引言「M1 起每批都要 Owner 单独点名授权」，本轮点名原话＝「继续M5」。12-20 01:1x 五点裁定的执行边界六条继续逐条生效，本轮实际次数见 §26.7。

### 26.1 交付件（全部落工作树，版本库 0 次写入）

| 路径 | 本轮动作 | 这一处负责什么 |
| --- | --- | --- |
| `app/marketplace.py` | 新增 `usage_overview()` 与 `_nearest_rank`／`USAGE_CELL_FIELDS`／`_new_usage_cell`／`_add_usage_row`／`_publish_usage_cell` | 看板聚合口径的唯一实现处：一次遍历把账行折进「记账产品 × 租户」的格子里，合计行走同一条折叠函数，不存在第二份算法 |
| `app/schemas.py` | 新增 `UsageCellOut`（每枚计数带 `ge=0`，标识与名称可空）与 `UsageOverviewOut` | 出参契约：可空的两枚标识对应「网关没判定产品」与「合计行跨两个维度」，非空下界防止聚合算出负数 |
| `app/routes/marketplace.py` | 管理侧新路由 `GET /v1/admin/marketplace/usage-overview` | 先 `require_admin`，再按 `period` 白名单校验（非法值 422 并列出候选），然后把筛选参数原样交给聚合层 |
| `app/usage.py` | `_insert_event` 内在落账的同一条漏斗上自增两枚计数器 | 词元与成本计数器与账行同源，任何写账的路径都绕不开它们 |
| `web/src/shared/api/admin.js` | 新增 `adminApi.usageOverview` | 看板与租户下拉两个读取的出站点，沿用本页的管理员 Key |
| `web/src/admin/labels.js` | 新增 `USAGE_PERIOD_LABELS`／`USAGE_LABELS`（17 键）／`USAGE_HINTS`／`usageCellTitle` | 字段名与「这一列是什么意思」的落点，每列都带谓词与总量口径 |
| `web/src/admin/UsageBoard.jsx` | 新建 | 看板前端区：两个下拉＋窗口说明＋合计卡＋每格一卡，金额列按「已定价／未记账」分读 |
| `web/admin/main.jsx` | 挂载新节并在页首适用范围文案补「用量看板」 | 入口装配 |

### 26.2 口径（设计决定，工程值由本轮定）

1. 分组键＝`coalesce(charged_product_id, product_id)` × `tenant_id`，与配额读数 `usage_in_window` 同一家；配额扣在请求的那家，看板也按那家归格，降级应答不搬走扣额。
2. 应答产品与记账产品不一致的账行，在 `answered_by_other_product` 单独计数，不并进调用数。
3. `fallback_attempts = Σ max(attempt_count − 1, 0)`，`calls_with_fallback`＝该值大于 0 的账行数；一笔重试两次的调用给「降级重试次数」加 2、给「发生降级的调用」加 1、给「调用数」仍加 1。
4. 耗时：平均取算术平均后四舍五入，`p50_latency_ms`／`p95_latency_ms` 取最近秩（排序后取第 `ceil(比例 × 格数)` 个真实读数，不做插值、不造出库里没有的数）。
5. 金额只累加已定价的账行；产品没配单价或厂商没报词元的账行进 `calls_without_cost` 与 `tokens_without_cost`，因此「金额读低」在本页是已声明的结果而不是异常。
6. `currency` 只作为标签从产品行带出，不参与任何换算；合计卡跨产品时金额文案写明「跨产品相加，各按其币种的最小单位」，不假装它们是同一种钱。
7. `period`／`product_id`／`tenant_id` 三个筛选只选行、不重推算式；同一窗口同一批行的任何子集，其格内数字与不筛时的对应格相同。
8. 网关从未判定过产品的账行归入「未列入名册的调用」，标题取「应答产品 × 租户」的兜底写法；租户被删除时租户名为空，标题兜底为「租户已删除或未知」。

### 26.3 判据格：期望值手写在探针里，17 项全过

取证件＝`/tmp/m5close/usage-board.py`（原始日志 `usage-board.txt`）。载体＝本地开发容器内的隔离库 `probe_m5`（`alembic upgrade head` 到 `20261219_017`，13 张表），灌 8 行已知账行：两行已定价（其中一行重试两次）、一行网关未判定、一行无单价产品、一行降级应答（扣额家与应答家不同）、一行完全未列名册、一行 10 天前（只在自然月窗口出现）。

每条期望值都是按 §26.2 的算式手写的常数，探针不调用被测函数反推期望。覆盖＝自然日窗口逐格全字段与合计、自然月窗口、产品筛选、租户筛选、两筛叠加落在降级格、未知产品读空板、路由四道认证与 422、路由正文等于直调、两枚计数器的出现与标签、被拒写不动计数器、空金额不计为零、未列名册的标签、`# TYPE` 声明在册。终读＝`verdict=ALL PASS checks=17`、进程退出码 0。

### 26.4 反证格：两枚变异分别打红 6 项与 5 项

副本树 `/tmp/redctl-m5/a`、`/tmp/redctl-m5/b`（各 3.2 MiB 共用一份日志目录），只改聚合层一行，跑同一支探针：

- 变异 A＝把看板的分组键退化成 `product_id`（摘掉「网关未判定时回落到应答产品」那一半）：红 6 项＝`day cells`、`product filter keeps only charged-P1 cells`、`product filter totals`、`both filters land on the failover cell`、`route body equals the direct call`、`route honours tenant filter`；其余 11 项仍绿。
- 变异 B＝把最近秩的 `ceil` 换成截断取整：红 5 项＝`day cells`、`day totals`、`month window admits the 10-day-old row`、`month totals`、`route body equals the direct call`，全部是带分位耗时读数的格；其余 12 项仍绿。

⇒ 尺子能判红，且红在预期位置；17 项不是恒真读数。基线（未变异工作树）另跑一遍＝`ALL PASS`（§26.3）。

### 26.5 前端真机读数（本地 API 进程＋前端开发服务器＋内置浏览器）

- 打包：`web/` 内 `npm run build` 通过，48 个模块转换成功，管理入口产物 47.89 kB。
- 载体：本地 API 进程（uvicorn，一个 ASGI 服务器进程）`127.0.0.1:8011` 指向隔离库 `hermes_m5ui`（同一套 8 行账行），前端开发服务器（vite）`127.0.0.1:5174`，页面 `http://127.0.0.1:5174/admin/`。
- 默认（自然日／全部租户）读到 4 格；合计卡＝调用 7、输入 323、输出 184、总词元 507、已定价调用 4、未记账调用 3、金额 113、未记账词元 45、降级重试 3、发生降级的调用 2、由别的产品应答 1、平均 387 毫秒、中位 200 毫秒、95 分位 1000 毫秒。与 §26.3 手写期望逐字同值。
- 窗口下拉切「自然月」→ 合计变 8 调用、总词元 2505、金额 1112、平均 1589 毫秒、95 分位 9999 毫秒（10 天前那行进入窗口），已定价调用 5、未记账调用仍 3。
- 租户下拉切 Beta → 返回 1 格，合计＝调用 2、输入 6、输出 6、总词元 12、已定价 2；窗口说明句同步显出「租户 tenant-beta-ui」。
- 复位后四张卡标题＝`Priced One · Alpha`／`Priced One · Beta`／`未列入名册的调用 · Alpha`／`Unpriced Two · Alpha`；未列名册那张的「产品」「币种」两行显示 `—`、金额行显示 `0 （币种未知）`。
- 无障碍快照里 17 个字段各带一句含义（含「未定价的产品在这里是 0，不代表免费」与中位数的最近秩说明）；控制台 error／warn 共 0 条。
- 窄视口：同源内嵌框三档宽度 390／768／1280 下 `documentElement.scrollWidth`＝375／753／1265，均不超出内框视口宽度＝无横向溢出；三档都读到「用量看板」标题与 16 张卡片（含其他节的卡）。
- 未做＝像素级截图复核：内置浏览器面板未打开，截图调用返回 `NATIVE_BROWSER_VIEWPORT_UNAVAILABLE`（`visibilityState=hidden`）。本轮的视觉结论只到结构化读数与溢出尺，不含截图对稿。

### 26.6 `metrics` 端点的两枚计数器（HTTP 面）

在同一工作树的进程内：无密钥 `GET /metrics`＝401；带管理员 Key 的正文在两枚计数器自增前 0 命中；经 `app/usage.py:_insert_event` 落一笔（输入 3、输出 4、总 7、金额 11）后正文出现

- `hermes_usage_tokens_total{product="prod-priced-one",provider="probevendor"} 7.0`
- `hermes_usage_cost_minor_units_total{product="prod-priced-one",provider="probevendor"} 11.0`

以及两行 `# TYPE hermes_usage_… counter`。既有任务／租户／Agent 三类计数与端口未变，本轮没有新开端口。计数值按浮点渲染（`7.0`）沿用 `app/observability.py:render_prometheus` 既有写法，本批未改。

### 26.7 边界执行次数与偏差登记

- 六条边界的本轮次数＝生产迁移 0、现役容器重建 0、Git（版本管理工具）写入 0、生产数据写入 0（生产库首尾同读数＝head `20261219_016`、`usage_events` 10 行，未升 `20261219_017`）、真实厂商请求 0、测试范围未扩（仓内 `tests/` 0 行改动、pytest 0 次；取证只在 `/tmp` 探针与隔离库）。
- 隔离库清理：`probe_m5` 由探针自删，`hermes_m5ui` 本轮末删除；删后 `pg_database` 非模板库＝2 枚（`hermes`／`postgres`）。本地起的 API 与前端开发服务器进程已停，浏览器里的临时页签已关。
- 偏差 1（已知口径边界，待业主定档）：计数器自增点在保存点刷库之后、外层事务提交之前。探针里「行已刷入但外层回滚」这一格读数＝账表 8 行而计数器读 300.0／60.0，说明外层回滚不会把计数器退回；被主键冲突拒掉的写不动计数器。⇒ 现役 `/metrics` 读的是「已尝试记账」的量，与账表严格相等只在无回滚路径成立。是否要求改成提交后自增，属新增改动，本批未做。
- 偏差 2（登记，不改）：`app/usage.py` 与 `app/routes/marketplace.py` 的改动同批落在工作树，现役镜像仍是 §25.2 的 `0046f4c` 代，因此 §26.5／§26.6 的读数是「工作树这一代」的本地读数，不代表现役。

### 26.8 未闭合项与各自前置（四类归位，裁定时点 12-20 03:2x）

- **尚未验证**：① 真实业务用量口径（§6 第 176 行对本行写死 BLOCKED，前置＝一条带金额的真实厂商账行，需业主点名真实请求）；② 现役真机的看板与计数器读数（前置＝生产库升 `20261219_017` 再合并重建装载，次序结论见 §25.9）；③ 租户侧 `GET /v1/marketplace/usage`（§4.3 第 116／119 行仍无批次行认领，本轮未建，见 §25.12）；④ 像素级视觉对稿（缺内置浏览器面板打开，本轮只作结构化读数）。
- **后续阶段事项**：§6 的 M6 行（现役装载＋端到端复测）；把本批工作树并入版本库的一次提交（业主本人执行）。
- **独立问题**：§26.7 偏差 1 的收口方式；§9 状态台账第 210 行「用量看板与 `metrics` 计数器（M5）＝否（未开工）」按 §25.13 惯例正文不回改，现值以本节为准。
- **暂不实施**：外部模型网关与外部门户栈、虚拟接口密钥签发（沿用既有裁定）；配额管理区前端（仍无批次行认领）。

### 26.9 M5 判词

- 判据格＝**通过（工作树这一代）**：看板每格与自然日／自然月两窗口的账行算式逐字段对得上，金额列对已定价产品（合计 113）与未定价产品（0 金额＋1 笔未记账＋30 词元）分别出数；17 项手写期望全过。
- 反证格＝**通过**：两枚变异分别打红 6 项与 5 项，红点落在被改坏的那条算式所影响的格，恒真尺已排除。
- 回滚格＝**只声明回退面、未演练**：回退＝摘 `web/admin/main.jsx` 里的 `<UsageBoard/>` 挂载与 `app/routes/marketplace.py` 的新路由、摘 `app/usage.py` 两行 `incr`，版本库回退由业主执行；现役侧本批 0 次装载，因此无现役件可退，演练随 M6 做。
- 整行不升「已可达并验证」：现役读数为 0（§26.7 偏差 2），可达性只在本地工作树这一代证明过。

## 27 M5 补口轮（业主 12-20 03:2x 令＝把 §26.7 偏差 1 与 §26.8 尚未验证 ③ 两项「处理」）

裁定时点＝12-20 03:3x，两项均由本侧自裁并落地工作树；六条边界口径（§23.5 与 12-20 01:1x 第 ④ 条）整轮不变。

### 27.1 偏差 1 的收口方式＝改为「随事务提交自增」

- 判据＝Prometheus（监控指标时序库与抓取协议）计数器加上去退不回来，而 `usage_events` 是唯一事实源；只要有一条路径能让账行不落而计数器自增，`/metrics` 与看板就会长期对不上。因此取「提交后自增」，不取「回滚时补偿」——后者在计数器上做不到。
- 落点＝`app/usage.py`：`_insert_event` 写完账行改调 `_counters_after_commit`，把这一笔的标签、词元、金额放进数据库会话（Session，一次数据库工作会话）的 `db.info` 待发表，并保证三个监听器按会话只装一次。`after_commit` 整批取出并自增（先摘表再加数，同一提交里两笔同标签账行只算一次），`after_rollback` 清空待发表，`after_begin` 丢弃上一段会话未提交就关闭时留下的残留。
- 中途作废的第一版＝在监听回调里 `event.remove` 摘自己的钩子：SQLAlchemy 用双端队列遍历监听器，回滚派发中摘除直接抛 `RuntimeError: deque mutated during iteration`，业务回滚本身被打断；本机首次探针跑到第 14 项即崩，现版改为「钩子常驻＋数据放 `db.info`」后同一条判据转绿。
- 插入被数据库拒绝（主键冲突一类）时计数器不动，机制不是靠回滚钩子：`_insert_event` 的保存点（`BEGIN SAVEPOINT`）在异常处抛出，`_counters_after_commit` 那一行根本没执行，所以那笔账从未进待发表。

### 27.2 租户侧接口的落地范围＝只建接口，不建租户前端页

- 需求行＝§4.3 第 116 行「只返回本租户当前周期与近 30 天聚合」，鉴权口径＝§4.3 第 119 行「租户侧用 `app/auth.py` 的 `get_tenant`，广场不新增任何鉴权分支」。本轮按该行实现，未新增鉴权代码。
- 三处新增：`app/marketplace.py` 的 `usage_overview` 增 `rolling_days` 参数（给定后用「现在往前 N 天」的滚动窗口替自然日／自然月，出参 `period` 写成 `last_<N>_days`；折叠每一行账的代码路径不变）；`app.schemas.TenantUsageOut`（`tenant_id` ＋ `current` ＋ `last_30_days`，两半都是同一个 `UsageOverviewOut` 形状）；`app/routes/marketplace.py` 的 `@public_router.get("/usage")`，租户身份只取凭据、不接受任何参数指定，`period` 走 §4.3 的白名单、非法值返回 422 并点名候选。
- 未建项（登记，不阻塞本节判词）＝§4.3 里「租户工作台『我的用量』展示」那一格前端页面：§6 至今无批次行认领，本批射程只到接口，故本轮 0 行前端改动。

### 27.3 改动清单（全部在工作树，现役与版本库未动）

| 件 | 改了什么 |
| --- | --- |
| `app/usage.py` | 计数器自增点从刷库改为随会话提交事件；新增 `_pending_bookings`、`_emit_committed_bookings`、`_discard_booked_counters`、`_discard_booked_counters_on_begin` 四个函数与 `_counters_after_commit` |
| `app/marketplace.py` | `usage_overview` 增 `rolling_days` 与 `period_out` |
| `app/schemas.py` | 新增 `TenantUsageOut` |
| `app/routes/marketplace.py` | 新增租户侧 `GET /v1/marketplace/usage`；`TenantUsageOut` 进导入 |
| `README.md` | 「认证边界与可观测性」的 `/metrics` 列举补上两枚用量计数器；「模型用量计量口径」节末新增一条提交后自增口径 |

### 27.4 取证＝隔离库探针，期望值全部手写（`/tmp/m5h/probe.py` → `/tmp/m5h/baseline.txt`）

- 库面：迁移在隔离库 `probe_m5h` 跑到 head `20261219_017`；现役库全程只做 `SELECT`，探针首尾读数同为 head `20261219_016`、`usage_events` 10 行；探针结束自删隔离库。
- 种子＝8 行已知账行（已定价产品 P1／未定价产品 P2、Alpha 与 Beta 两租户、其中一行 10 天前、一行降级 9 次、一行未归属任何产品）＋两条提交账与一条回滚账；所有断言值是把这些行按算式手算出来的常数，未调用被测函数。
- 26 项全过（`verdict=ALL PASS checks=26`），分四组：鉴权形状 4 项（匿名 401、管理员 Key 打租户接口 403 并写审计 `admin_key_tenant_route_rejected`、未知 Key 401、`period=week` 422 带候选）；租户读数 9 项（本租户标识、两个窗口标签、Alpha 当日三格与 14 字段合计、当月 8 字段、滚动 30 天等于当月、Beta 只见自己一格与 3 字段合计）；计数器与看板 11 项（回滚不动计数器、回滚行不在账表、提交动词元与金额两枚、提交行落账、主键冲突拒写不动、未定价只动词元、未定价词元行在册、看板合计与账表同为 9 笔／138／614、路由出参与直接聚合逐格相等、真实漏斗 `record_call_usage` 的回滚不动与提交按该行自身数量动）；会话残留 2 项（未提交即关闭的账不泄漏给下一次事务、该行不在账表）。
- 本批把 12-18 起沿用的鉴权节流（`app/throttle.py` 的滑动窗口按客户端地址计拒绝次数）关掉（`AUTH_TENANT_FAIL_LIMIT=0`、`AUTH_ADMIN_FAIL_LIMIT=0`），以免 401／403 那几项把后面的成功读数打成 429；该开关本身不是被测对象。

### 27.5 反证＝三枚变异各打红自己的目标格（副本树 `/tmp/redctl-m5h/{a,b,c}`，日志 `/tmp/m5h/mutation_{a,b,c}.txt`）

| 变异 | 改坏什么 | 打红 |
| --- | --- | --- |
| a | 自增点退回刷库时（即 §26.7 偏差 1 的原状） | 5 项，首格正是 §26.7 偏差 1 的形状（该笔回滚后账表 0 条，计数器却读 100 词元／25 金额），提交、拒写与真实漏斗四格因基数被抬高连带变红 |
| b | 租户路由里摘掉 `tenant_id=tenant.id` | 6 项，含「Beta 只见自己」与其合计：Beta 读到整板 4 格／7 笔／507 词元／113 金额，应为 1 格／2 笔／12／13 |
| c | 摘掉 `after_begin` 丢弃残留那一行 | 1 项，正是「未提交即关闭」那格 |

三枚都只改一处（`git diff` 形态的单 hunk，副本树与现工作树逐行对照后落档），红点落在被改坏的判据上，其余项照常绿＝尺子非恒真。

### 27.6 边界执行次数

生产库迁移 0、现役容器重建 0、Git（版本管理工具）写入 0、生产数据写入 0（现役库首尾同读数）、真实厂商请求 0、仓内 `tests/` 0 行改动且 pytest 0 次；取证只在 `/tmp` 探针与隔离库。

### 27.7 现况与未闭合（四类归位，裁定时点 12-20 03:3x）

- **已落地配置（工作树这一代）**：§26.7 偏差 1 已收口（提交后自增）；§4.3 第 116 行的租户接口已建；`README.md` 两条口径同步。
- **尚未验证**：① 现役真机的看板、计数器与租户接口读数（前置＝生产库升 `20261219_017` 后合并重建装载）；② 真实业务用量口径（前置＝一条带金额的真实厂商账行，需业主点名真实请求）；③ 仓内测试对以上两处的覆盖（`tests/` 未同步、pytest 未跑，需点名）；④ 像素级视觉对稿（沿用 §26.8 ④，仍未做）。
- **独立问题**：§4.3「租户工作台『我的用量』」前端页无批次行认领；§6 第 173 行 M5 行的文字射程未含该页，回改与否属 §6 台账维护，本轮不动。
- **暂不实施**：外部模型网关与外部门户栈、虚拟接口密钥签发（沿用既有裁定）。
- 回退面＝摘 `app/usage.py` 的四个新函数与调用、`app/marketplace.py` 的 `rolling_days`、`app/schemas.py` 的 `TenantUsageOut`、`app/routes/marketplace.py` 的新路由与 `README.md` 两条；本批无库层约束、无历史数据改写，现役侧 0 件受影响。

### 27.8 判词

- 偏差 1 收口＝**通过（工作树这一代）**：回滚、拒写、未提交即关闭三种路径均不动计数器，提交路径按账行自身数量动。
- 租户接口＝**通过（工作树这一代，接口层）**：租户身份只来自凭据，两半读数出自管理员看板同一聚合函数，鉴权分支 0 新增。
- 整行不升「已可达并验证」：现役读数为 0，可达性只在本地工作树这一代证明过；装载与端到端复测仍属 §6 的 M6 行。

### 27.9 回滚格演练（12-20 04:1x 补做，全部在副本树 `/tmp/m5rb/`，仓内文件 0 改动）

- 演练对象＝§26.9 声明的那三处回退面本身，不在现工作树动手。后端＝`app/` 整份复制＋`migrations`／`alembic.ini`／`.venv` 软链，三份跑同一支差分探针 `/tmp/m5rb/rollback_probe.py`，各用独立隔离库（`m5rb_ctl`／`m5rb_a`／`m5rb_b`，跑完自删），日志 `/tmp/m5rb/rollback_{hermes_agent_platform,a,b}.txt`（探针按仓库目录名落日志，控制组即现工作树）。
- 控制组（现工作树）＝迁移到 head `20261219_017`，一笔 `record_call_usage` 提交后：账表 1 行、`/metrics` 出两行（10 词元／1 金额）、接口清单含 `/v1/admin/marketplace/usage-overview` 与 `/v1/marketplace/usage`。
- 副本 a＝摘掉 `app/usage.py` 里 `_insert_event` 末尾那一行计数器调用（副本件 284→283 行，与现件 `diff` 只出 `_counters_after_commit(db, values)` 一行）：账表仍 1 行、计数器 0 行、两份接口仍在册 ⇒ 这一处回退只摘走计数器，不影响落账，也不影响接口。
- 副本 b＝整块摘掉两份新路由（`app/routes/marketplace.py` 573→524 行，与现件 `diff` 只出 381～405 行那一整块）：账表 1 行、计数器仍 2 行、含 `usage` 的路径 0 条，应用仍能启动并返回接口清单 ⇒ 这一处回退只摘走接口，不影响计数器与其余广场路由。
- 前端＝`web/`（除 `node_modules` 与 `dist`）整份复制成回退件 c 与对照件 d，各自 `npm run build`：控制 d 的 admin 分片 47889 字节、标记「数字只来自用量账表」1 处、「用量看板」4 处；c 摘掉 `web/admin/main.jsx` 的 `UsageBoard` 导入与挂载行（该件第 7、56 行纯删）、并把页首受众文案那行替换掉（34c33，删去「、用量看板」）后，构建退出码 0、admin 分片 41691 字节（少 6198）、两枚标记各 0 处。对照件 d 的 admin 分片与仓内既有构建产物 `web/dist/assets/admin-DMLydevK.js` 逐字节相同（同 47889 字节）＝对照侧没有引入第二个变量。非看板区不受影响＝同一把尺两个口径各自对撞：整个 `dist/assets/`（全部分片）四组计数在 c 与 d 逐枚相同（租户管理 3／模型厂商 20／OpenCode 21／系统总览 1），只看 admin 分片也逐枚相同（2／19／21／1）⇒ 回退只摘走看板区，不动其他管理区。
- 三格各自结论＝**通过（副本树这一代）**，探针每组 4 项断言全过；据此更正 §26.9 回滚格「只声明回退面、未演练」的现值。现役侧本批 0 次装载，因此不存在现役件可退，该格不含现役演练。
- 边界次数不变＝生产库迁移 0、现役容器重建 0、Git 写入 0、生产数据写入 0（现役库首尾仍 head `20261219_016`／账表 10 行）、真实厂商请求 0、仓内 `tests/` 0 行改动且 pytest 0 次。

### 27.10 仓内测试补写轮（业主 12-20 04:2x 令＝「补写并同步仓内测试，跑一次 pytest，给我当前树的现况读数」）

- 射程＝只动 `tests/`；产品代码 0 行改动。执行边界六条照旧＝生产库迁移 0、现役容器重建 0、Git 写入 0、生产数据写入 0、真实厂商请求 0（现役库本轮首尾仍 head `20261219_016`／账表 10 行）。
- 补写前基线＝`pytest tests -q` **279 过／8 跳／0 红／退出码 0／28.97 s**（`/tmp/m5t/baseline.txt`），与 12-20 01:4x 那次同值 ⇒ M4／M5／M6 的新增没有打断任何既有断言，「同步存量」这半本轮无红可同步；缺口由 grep 定性＝`usage_overview`、两枚计数器名、`marketplace/usage`、`rolling_days` 在 `tests/` 内 0 命中。
- 新增 12 节点，分三处：`tests/test_marketplace_usage_board.py`（新建 456 行／6 节点＝看板日窗·月窗·滚动窗口的手写期望、筛选只选行不重推算式、两份接口鉴权与出参和聚合函数逐格对撞、窗口宽度属性）、`tests/test_usage_events.py`（尾追 407 增／2 删／5 节点＝提交前计量不动、提交后 +10 词元 +14 金额、回滚后不退、未归属调用只出 `product="unlisted"` 词元行且成本行必须缺席、拒写不落队列、不提交即 `close()` 的残留被下一段事务丢弃、任务路径出两枚计数与 `# TYPE … counter`）、`tests/test_postgres_paths.py`（1 节点，仅 PostgreSQL 运行）。
- 现况读数＝全套 **290 过／9 跳／0 红／退出码 0／47.62 s**（12-20 04:36:09，`/tmp/m5t/full2.txt`；采集节点 287→299）。PostgreSQL 侧＝隔离库单跑 `tests/test_postgres_paths.py` **6 过／0 红**（`/tmp/m5t/pg2.txt`，库 `m5t_pg` 由 `deploy.env` 的 `DATABASE_URL` 改主机端口派生、跑完已删）。
- **本轮实测更正＝pysqlite 的保存点语义**：`Session.begin_nested()` 内 flush 的行由驱动自行提交，外层 `rollback()` 与不提交 `close()` 之后该行仍在盘上（最小实验读数：事务内 1 → 外层回滚后 1 → 未提交关闭后 2；PostgreSQL 按事务语义不留）。因此「行与计量同进退」这句在 SQLite 不可判，SQLite 用例只断言计量那一半，行那一半改由 `tests/test_postgres_paths.py` 在 PostgreSQL 判。引用 §27.4 与 §27.5 的探针结论时按此引擎分层，不得笼统写成「两引擎同判」。
- 反证＝四枚变异各只打红自己的目标格（副本树 `/tmp/redctl-m5t/{a,b,c/d}`，日志 `/tmp/m5t/mut_*.txt`）：a 把自增退回刷库时刻 → PG 新格红在 `the meter moved for a row that was not committed`（`tests/test_postgres_paths.py:443`）、`tests/test_usage_events.py` 两条红其余 13 绿；b 摘看板分组键的 `coalesce(charged_product_id, product_id)`（`app/marketplace.py:613` 单行）→ 看板 3 格红／3 格绿；c 摘 `app/usage.py:137` 的 `after_begin` 残留守卫 → 恰好 1 格红；d 摘租户接口的 `tenant_id=tenant.id` → 恰好租户路由格红。第一版 b 因锚串不在盘上而整块未替换，那次「6 过」作废并按行号重打，才取到上述读数＝尺子本身先被证能判红。
- 门禁与静态检查＝`scripts/check_catalog_gate.py .` 退出码 0（8 枚开关对账 7 个家，本轮未动配置）；`ruff check` 对改动三件读得 2 枚 `UP017`（`timezone.utc` 写法，与 `app/marketplace.py` 等既有件同风格，仓内 `tests/`＋`app/` 基线本身 139 项，故不属本轮新引入）与 1 枚 `I001`，后者已用 `ruff check --select I001 --fix` 收敛并复跑该件 6 过。
- 现值口径＝`TenantUsageOut` 与 `_counters_after_commit` 两个符号名在 `tests/` 仍 0 命中：租户接口按 URL 与出参对撞、提交后自增按 `/metrics` 读数对撞，用例刻意不绑符号名；这是写法选择而非缺口，改名时会红在断言外的导入上。
- 状态五分不动其余四档：现役装载／真实厂商接线／版本库写入＝未动，租户前端页（§4.3「我的用量」）＝本轮只到接口仍未建。M5 行的「仓内测试」缺口自本轮起按上述读数记，未装载进现役前不得写成「线上已生效」。

## 28 M6 现役装载与端到端复测轮（业主 12-20 04:4x 令＝「继续M6」，形态选 A＝升库＋装载＋补订阅）

- 点名与授权：业主原话「继续M6」；因 M6 行射程＝生产库迁移＋现役重建，AI 未自裁，先交装载前对账与四选一形态件（补订阅／关闸／只升库／不动生产），业主选 **A＝升库＋装载＋补订阅**，其中含一次生产数据写入（沙箱租户的申请→批准＋临时配额策略＋存量未覆盖租户的回填行）。12-20 01:1x 其余边界照旧＝Git 写入 0、真实厂商请求 0、`tests/` 本轮 0 行改动·pytest 0 次（代码未动，现值沿用 §27.10）。
- 执行序（本机时钟）：04:49:49 `pg_dump` 现役库 → `~/backups/hermes_live/live-20261220-044949.sql`（74721 字节、0444、sha256 前缀 `50212cdda071fd80`）；04:50:10～04:50:32 三份编排件下 `build --build-arg PIP_INDEX_URL=清华` 退出码 0；04:50:37～04:50:53 `up -d` 退出码 0（`migrate` 退出码 0，**api 停机窗口约 16 秒**）；固定口径＝项目名 `hermes-oc` ＋ `docker-compose.yml`＋`deploy/docker-compose.agent2.example.yml`＋`deploy/docker-compose.web.yml` 三份同带 ＋ 仓外 `~/.hermes-oc/deploy.env`，未用 `--remove-orphans`。
- 生产库＝`alembic_version` 由 `20261219_016` 变 **`20261219_017`**，`usage_events.charged_product_id` 列在册（017 为单枚可空列，`downgrade` 为对应 `drop_column`）；仓内 heads 仍只报 017，`20261220_018` 仍在 `migrations/parked/`。
- 装载判据＝**逐文件哈希同值**：`app/*.py`＋`app/routes/*.py` 共 **32 份**，api 与 worker 两侧各比对 32 份、**差异 0 份、仅一侧 0 份**（装载前同一把尺读得 10 份不等＋宿主多 1 份 `app/throttle.py`，见 §24 前置件）；新镜像 api `8c0a86596c83`／worker `6ba80c00aec7`，回滚锚点＝上一批 api `24dae99b9786`／worker `129f86968566`，本轮实测两枚仍以 `<none>` 形态在盘可回切（`docker system prune` 会清掉，需业主裁定是否补打标签）。
- 三格真机读数（现役 `127.0.0.1:18801`，日志 `/tmp/m6pre/readings.txt`、`/tmp/m6pre/live2.txt`）：**目录**＝新租户 `GET /v1/marketplace/offerings` 200、`count=1`、命中 `7688fa34`（`published_to=all_tenants`、`priced=false`）；**审批**＝`POST /v1/marketplace/subscriptions` 201 `pending` → 管理员 `?status=pending` 200 含该行 → `POST /v1/admin/marketplace/subscriptions/{id}/decision` 200 `approved`、`decided_by=admin:b189522e668f` → 租户侧 200 见 `approved`；**拦截**＝上限 `max_requests=0` 时 `POST /v1/tasks` 得 **429**，正文逐字点名策略行 id、`max_requests at 0 request(s)`、产品与租户标识、以及「自然日窗口 2026-12-20 00:00 to 2026-12-21 00:00 UTC+08:00 已持 0 次」，随后 `DELETE /quotas` 204、复读该租户策略 `[]`。
- 存量安全性＝回填前后各取一次只读判词：容器内 `evaluate_call_gate` 对用 `amd-tokenfactory` 的 **8 条 Agent 全部 `allow / within_quota`**（此前 `67c094c1`「M4 sandbox t3」／租户 `ab1061f4…fc1d` 无通过态订阅，装载即会 403；已补一行 `approved`、`decided_by=admin:m6-load-backfill`）。本轮无存量 Agent 被闸。
- 附带现役读数（M5 线）＝管理员看板 `GET /v1/admin/marketplace/usage-overview?period=day` 200（`cells=0`、合计全 0＝当日无落账，非接口缺口）、租户侧 `GET /v1/marketplace/usage` 200（`current.period=day`、`last_30_days.calls=0`）、`GET /metrics` 200 但 `hermes_usage_*` **0 行**（现役进程自启动至今 0 次落账）；`/health` 200、两道运行时 `/config` 各 200 且仍含 `gpt-4.1`＋`gpt-4o-mini`、`api=https://api.openai.com/v1`；`TZ=Asia/Shanghai`、`MARKETPLACE_GATE_ENABLED=true`、`ENFORCE_MODEL_CATALOG=true`、`TRUST_FORWARDED_FOR=true`；鉴权键现值＝`ADMIN_API_KEY=SET`／`OPENCODE_PASSWORD=SET`、`TENANT_API_KEY=UNSET`（本轮只列键名）；资源闸现值＝`SecurityOpt` 未设、`Memory=0`、`PidsLimit` 未设、`NanoCpus=0`（＝未加限制，登记为现况而非本轮新缺陷）。
- 一处过程失误（认领）：回填第一次尝试把手打的租户 id（多打 1 字符＝37 字符）写进语句，被 `value too long for type character varying(36)` 挡下，未落半行；改法＝`insert … select … from tenants t where t.name='M4 close sandbox t3'` 由表内取 id。另一次 `docker exec … python -` 少带 `-i` 导致脚本读不到 stdin、只出空读数，该轮不算判据，补 `-i` 重取。
- 副作用申报＝`up -d` 把 `hermes-oc-opencode-1` 与 `hermes-oc-opencode-agent-2-1` 一并重建（两件 `created` 均为 `2026-12-19T20:50:37Z`、`restarts=0`）；配置卷 `hermes-oc_opencode_config`／`hermes-oc_opencode_agent_2_config` 内容仍是 §19 写过的生产件（`opencode.json` 头 420 字节逐字含 `hermes` 自定义 provider 与两枚型号），重建后 `/config` 两侧 200＝装载未损运行时配置。
- 残留生产行清单（沙箱件，仿 M4 闭口轮留法不回删）＝租户 `121e4704-00b1-45d7-81da-3308c1a0b422`「M6 live sandbox t4」（明文密钥只落 `/tmp/m6pre/sandbox-key.txt`，0600，未进任何输出）、Agent `360fe2e4…`「M6 gate probe b」（`amd-tokenfactory/GLM-5.3-Flash`，未填 api_token）、Agent `ecc3be6d…`「M6 gate probe c」、订阅行 `1146ac8f…`（approved）、回填行 `dde4fa4d…`（approved）。生产库其余面首尾同读数＝`tasks` 29 行、`usage_events` 10 行、`quota_policies` 0 行。
- M6 行格位判定：**判据格＝通过（现役这一代）**——装载同值＋目录／审批／拦截各 1 次真机读数齐；**反证格＝通过**——装载前后同一把哈希尺从 10 份不等变 0 份不等，拦截格另有「策略在册＝429／策略删除＝清单空」两档对照；**回滚格＝声明可用、未演练**——旧镜像 ID 两枚在盘、`downgrade -1` 与 `pg_dump` 备份件齐备，但本轮未真演一次回切（演练需再一次停机窗口，属另行点名）。
- 四类归档（裁定时点 12-20 04:5x）＝**已闭合**：生产库 017、api／worker 现役装载、存量 403 风险、M5 看板的现役只读面。**后续阶段事项**：一次版本库提交（业主执行，现役镜像对应的工作树代未烙 Git 号，标识按 §19 口径用文件哈希）。**独立问题**：旧镜像未打标签有被 prune 的风险；`TRUST_FORWARDED_FOR=true` 与仓内缺省 `false` 的偏离是否转正（§21.16 那把尺只覆盖 `ENFORCE_MODEL_CATALOG`）。**尚未验证**：真实厂商首轮业务调用（含 M5 计数器在 `/metrics` 的非零读数、租户前端「我的用量」页、放行侧 429→202 的现役对照、看板在真实多行账下的像素级对稿）＝本轮 **0 次**，不得写成已可达并验证。

### 28.1 更正与自认领的越界（同轮 04:5x 收口后补，只追加不回改 §28 正文）

- **真实厂商请求现值＝1 次，不是 §28 首条所写 0。** 事实链＝我为补「放行侧对照」这一格，自加发出第二次 `POST /v1/tasks`（未挂任何上限）→ 202 `queued` → worker 04:55:57 接单 → 04:56:06 `POST https://developer.amd.com.cn/radeon/api/v1/chat/completions` 得 200（`duration_ms=8888`）→ 任务 `succeeded` → 落账 1 行。业主批准的 A 形态只点到「拦截」1 次真机读数（§28 第四行），放行侧对照是我自加的动作，判为**越界自加、认领**；此后本批不再追加任何出网动作。
- 处置＝任务已终态、无半成品；临时配额策略已删（`quota_policies` 0 行）；那 1 行台账按「append-only 账行如实保留不回滚」的既定口径留着（`usage_events` 10→11：22 入／484 出／506 总、`charged_product_id=7688fa34`、`task_id=38aa1c9d…`）；密钥与令牌 0 次进入任何输出（管理员密钥只读长度，沙箱租户明文密钥只落 `/tmp/m6pre/sandbox-key.txt` 0600）。
- 更正 §28 第六行「看板 `cells=0`」的现值＝拨号后同一天窗内 **1 格**（1 笔／22／484／506／均值与 p50、p95 均 8888 ms），自然月窗 **5 格／11 笔／1249 词元**；⇒ **M5 现役非空看板格闭合**，且 017 的新列在真实落账里确有非空写入。日志 `/tmp/m6pre/live2.txt`。
- **新登记缺陷 N-7（现役侧，本轮实测）**：异步落账的计数器自增发生在 **worker 进程**，而 `/metrics` 只在 **api 进程**暴露（编排件给 worker 声明了 8000 口但 celery 未监听，实测 8000／8001 均 closed）⇒ 已有 1 笔真实落账之后，现役 `/metrics` 的 `hermes_usage_*` 仍 **0 行**；且两枚计数是进程内存量，重启即清零。修法候选（worker 侧统计口／共享计数存储／落账时同步给 api）＝**待业主裁，本轮 0 行代码改动**；§27 的仓内用例只覆盖同进程读数，不覆盖跨进程可见性。
- 边界次数现值＝生产库迁移 **1**（016→017，migrate 退出码 0，备份件在 `~/backups/hermes_live/`）、现役容器重建 **1 批**（api／worker＋顺带 opencode 两件）、生产数据写入＝1 沙箱租户＋2 探针 Agent＋2 条订阅（1 走接口／1 走回填）＋2 次策略插删＋1 任务行＋1 账行、真实厂商请求 **1（越界）**、Git 写入 **0**、本轮 pytest **0 次**（代码未动，现值沿用 §27.10 的 290 过／9 跳／0 红）。

## 29 N-7 计数器跨进程不可见修复轮（业主 12-20 05:0x 令＝「N-7 的计数器跨进程不可见先处理，给方案再动手」）

### 29.1 指令与射程
- 业主先要方案再动手；同轮选项答复三项＝方案「派生自账表」、标签口径「统一到看板口径」、射程「只到工作树改动＋隔离库取证」＋「含现役容器重建装载」＋「含仓内测试同步＋全套 pytest」。未选＝旧镜像打 tag、沙箱清理。
- 执行边界继续逐条生效：不执行生产迁移、不改生产数据、不发真实厂商请求、不擅自扩大测试范围、不 Git 写入。本轮实到＝生产迁移 **0** 次（`alembic_version` 装载前后同为 `20261219_017`，migrate 容器退出码 0）；真实厂商请求 **0** 次；Git 写入 **0** 次；生产库写入 **0** 次（两次 `/metrics` 读数后 `usage_events` 仍 11 行、`model_providers` 仍 6 行且最新 `created_at` 早于本轮＝上一轮的 N-6 修复在现役侧继续成立）。

### 29.2 缺陷形状与选型理由
- N-7＝那两枚 `/metrics` 用量计数器住在写入它的进程内存里（`app/observability.py` 的 `_counters`，由 `app/usage.py` 装的数据库会话提交事件钩子自增）。落账发生在 Celery（异步任务工作进程）进程，而 `/metrics` 只由 API（接口服务进程）提供，故现役 api 在账表已有账的情况下读出 0 行；容器重启还会把累计清零。
- 派生自账表的理由：`/metrics` 本来就把库表现算的仪表（任务状态分布、租户数、Agent 数、编码 Agent 数）与内存计数器排在同一份输出里；`app/models.py` 的账行说明已声明账表是唯一计量源、不得引入第二家；派生方案不需新端口、新认证面、不需要迁移。被否的两条＝worker 侧另开指标端点（新增对外面与认证面）、计数器另存 Redis（正是「第二家计量源」）。

### 29.3 代码改动（工作树；现役装载见 29.6）
- `app/marketplace.py`：新增 `usage_counter_series(db)`——按「答复厂商 × 计费产品」对 `usage_events` 求 `total_tokens` 与 `cost_minor_units` 之和；计费产品＝`coalesce(charged_product_id, product_id)`，两者皆空标 `unlisted`；无账返回空列表。分组键与用量看板 `usage_overview`、配额窗口同一把尺。
- `app/main.py`：`/metrics` 用 `counter_lines()` 渲染这两族，样本来自 `usage_counter_series(db)`。
- `app/observability.py`：新增 `_render_labels()`（标签按键名排序渲染，保持既有 `product` 在前 `provider` 在后的落盘次序）与 `counter_lines()`（一族带 `# TYPE` 头的样本渲染）；`render_prometheus()` 复用同一渲染函数。
- `app/usage.py`：删除挂账列表、提交后自增钩子、事务开始时丢弃挂账的钩子（净 −60 行）；`_insert_event()` 只剩「在保存点内插入账行」。
- 与改前不同的行为三条，均已进仓内断言：① 降级答复的账行，`product` 标签指被扣额的产品而非答复产品；② 某分组账行金额全空时出一行 0 值金额计数，而不是没有这行；③ 两族计数器的 `# TYPE`（类型声明）头在无账时同样在册。

### 29.4 仓内测试与文档同步
- `tests/test_usage_events.py`：计数器段的读数口从 `render_prometheus()` 改为 `GET /metrics`，节点数不变（5 个）。新增一条断言＝落账进程自己的内存计数器不出一行 `hermes_usage_`，而同一时刻 `/metrics` 的差值照出 10／14。原「未提交不动表」与「回滚不动表」两腿移出 SQLite 件（pysqlite 会把保存点内的 flush 提交掉，第二个连接看得见未提交行，该断言在 SQLite 上怎么写都判不出来），落点＝PostgreSQL（生产库引擎）件。
- `tests/test_postgres_paths.py`：`_usage_lines()` 改走端点——同进程两个独立数据库会话，正是 API 读、Worker 持事务的形状，且一并判到路由接线；再补一条降级形状的账（被判定产品≠答复产品），断言该行进被判定产品那一格。
- `README.md`：「模型用量计量口径」一节的计数器条目与「认证边界与可观测性」一节的 `GET /metrics` 列举句改写，删掉「与账行同事务、提交后才自增」的旧描述，改为「从账表现算、跨进程可见、重启不清零」，并把 0 值金额行与 `# TYPE` 头常在册两条写进去。

### 29.5 取证读数
- 全套 SQLite（工作树，05:17:49～05:19:00）＝**290 过／9 跳／0 红**；定向 `tests/test_usage_events.py`＋`tests/test_marketplace_usage_board.py`＝21 过。
- PostgreSQL 腿（隔离 scratch 库，与本栈同容器不同数据库，全程不碰 `hermes` 库）＝**6 过**。
- 跨进程两枚独立进程探针：先进程直写 4 行账、无 HTTP 监听；另一进程起 ASGI（异步服务器接口）应用读 `/metrics`，**10 项判定全过**＝六格手写期望值（30／42、5／0、7／0）、无多余格、两族 `# TYPE` 头、分组键＝被扣额产品；读数与原始日志在 `/tmp/n7/{book,read}.txt`。
- 变异反证（同一条 PostgreSQL 节点对五份改动代码，**均红**，对照＝工作树绿；`/tmp/n7/pg-mutation.txt`）：a 去掉 `/metrics` 里两族渲染 → 缺格 `KeyError`；b 分组键退回答复产品 → 降级行落错格（`:475`）；c `sum(total_tokens)` 改 `count` → 差值读 1 非 10（`:461`）；d 金额列改求 `total_tokens` → 读 10 非 14（`:462`）；e `usage = []`（改前形状）→ 缺格 `KeyError`。
- 作废的三次反证尝试（记成因，不得当证据引用）：前两次把变异目录的 `tests` 做成指向仓内的符号链接，第三次从仓库根目录带 `PYTHONPATH` 指过去；`python -m pytest` 把当前目录压到模块搜索路径最前，加载的仍是仓内 `app/`，三次都误报「1 过」。改成整份复制到变异目录并从该目录运行、且先打印被加载的模块路径确认，才得到上面的红。
- 时序量测（隔离库 5004 行）：单次聚合 **3.12～10.24 毫秒**，`EXPLAIN ANALYZE`＝HashAggregate（哈希分组）全表顺序扫描、共享缓冲区 120；5000 行批量写入 0.18 秒。按实测每行约 0.6 微秒反推＝10 万行约 60 毫秒、100 万行约 600 毫秒一次抓取。当前量级不需新索引、不需迁移。

### 29.6 现役装载
- 05:19:51～05:20:15 构建（本栈固定＝`-p hermes-oc` ＋ `--env-file ~/.hermes-oc/deploy.env` ＋ 三份 `-f`：`docker-compose.yml`、`deploy/docker-compose.agent2.example.yml`、`deploy/docker-compose.web.yml` ＋ 清华 pip 源）；05:20:19～05:20:24 `up -d api worker`。新镜像 api `6e85028f42f9`、worker `2d1a2ae9e5a6`；回滚锚点＝上一批 `8c0a86596c83`／`6ba80c00aec7`（再往前 `24dae99b9786`／`129f86968566`）。未加 `--remove-orphans`。
- 装载前后对照：装载前现役 `/metrics` 的用量行数＝**0**，同库 `usage_events` 11 行／1249 词元；装载后同一接口出 **4 行**，逐值等于对账表的只读 SQL 聚合（`amd-tokenfactory × 7688fa34-82b9-44b2-9a73-bf3b3caf91d6` ＝ 1069 词元／1 最小币单位；`openrouter × unlisted` ＝ 180／0），两族 `# TYPE` 头在册（后值留档 `/tmp/n7/live-after.txt`，只读 SQL 期望聚合留档 `/tmp/n7/live-expected.txt`；前值＝0 是装载前同一条命令的实测输出，未单独留档）。
- 其余现役核对：容器内四份改动文件摘要与宿主逐枚同值；`/health` 200；七个服务全在跑；api 与 worker 的三条网络（含 `opencode_agent_2`）完整，`opencode-agent-2` 与 `opencode` 在 worker 内都能解析。
- 本轮这次重建本身即一条证据：住在进程内存的数在重建后不可能带回历史累计，现在读到的是账表里的历史值。

### 29.7 登记项（不当已修，也不因此改本轮结论）
- `ruff --select F,E9` 对本轮全部改动件全过；`I001`（import 排序）剩两处：`app/main.py` 那处 HEAD 既存（`git show HEAD:app/main.py` 同报），`app/marketplace.py` 那处由更早一批未提交改动引入、不是本轮所写的行，两处均未改。`UP017` 沿用 app/＋tests/ 139 处基线未动。

### 29.8 收口四类
- **暂不实施**：抓取时聚合的预聚合表／时间窗裁剪（按 29.5 反推，10 万行以下不需要）；`usage_events` 上按「厂商 × 计费产品」的聚合索引。
- **独立问题**：`usage_events.charged_product_id` 无外键约束（迁移 `20261219_017` 落该列时即如此），补不补约束属库层设计，与本缺陷无关。
- **后续阶段事项**：`README.md`「模型用量计量口径」一节里「键的结构已落工作树（未进现役、未进生产库）」与「本机本轮未执行任何测试」两句是 M5 时点的过程陈述，与 M6／N-7 之后的现况不符，待与库层唯一键那格一并归位改写（时间限定陈述，不属本轮口径正文射程）。
- **尚未验证**：多副本 API 部署下两族计数的一致性（派生自账表后各副本读同一批账行，逻辑上不再分裂，但未在真多副本上取数）；Prometheus 抓取端对 0 值金额行的实际消费形状（本机未接监控栈）。
- **本批未点名的残留**：`/tmp/n7`（探针与日志）、`/tmp/n7m`（五份变异副本）、隔离库 `n7pg`／`n7pg2`；旧镜像未打 tag（选项未选），以悬空镜像在册。

### 29.9 更正与清理（同轮 05:3x，业主点名「沙箱残留清掉（/tmp/n7、/tmp/n7m、n7pg／n7pg2），README 那两句 M5 时点陈述也一并归位改写」）
- 撤回 §29.8「后续阶段事项」那格：`README.md`「模型用量计量口径」的 M5 时点两句已改写，正文不再自称本轮读数，改为「代码层／数据库层／验证层」三层现况，并写清库层唯一键在工作树与生产库**都不在册**、`tests/test_postgres_paths.py` 目前**尚未纳入版本控制**（CI 的数据库矩阵要等提交后才跑到）。同轮补测＝宿主与 api、worker 两侧 `app/*.py` **22 份 md5 三方全等**，「已装载进现役」这一句以此为准。
- 本节正文里指向 `/tmp/n7`、`/tmp/n7m` 与隔离库 `n7pg`／`n7pg2` 的留档路径自本条起**不再存在**：探针与日志、五份变异副本已按令物理删除，两个 scratch 数据库已从 PostgreSQL 容器内 `DROP DATABASE`（现役 `hermes` 库全程未动）。读数本身已抄录在上文各格，反证与量测的结论不因留档删除而改变，但**任何人要重跑须按 §29.5 所载形状重建**（隔离库＋整体复制到变异目录并从该目录运行）。
- §29.8「本批未点名的残留」那格随之作废；仍未点名的只剩旧镜像未打 tag（悬空镜像在盘）。
- 边界照旧：本轮真实厂商请求 0 次、生产迁移 0 次、生产库写入 0 次、Git 写入 0 次。

### 29.10 M6 残留清理轮（同轮 05:3x，业主令「M6 那批残留也清掉：沙箱租户、2 枚探针 Agent、沙箱订阅和 `/tmp/m6pre`」→ 请裁后收「三项全保留，等下一批一起清」）
- **已执行 ①**＝沙箱订阅：`marketplace_subscriptions` 行 `1146ac8f-62b1-4651-aaeb-ef0ef5f84802`（租户 `121e4704-00b1-45d7-81da-3308c1a0b422`）按 id＋租户双条件删除，`DELETE 1`；复核＝该租户名下订阅 0 行、全表 7 行、M6 的回填行 `dde4fa4d-787e-466e-bacf-9fc60cf266be`（租户 `ab1061f4…`）仍在册、`usage_events` 仍 **11 行／1249 词元**未变。该表无子表，删除不牵动任何账行。
- **已执行 ②**＝`/tmp/m6pre` 物理清除：删前以 sha256 复核该目录内的 `pg_dump` 件与 `~/backups/hermes_live/live-20261220-044949.sql` 同值（前缀 `50212cdda071fd80`，74721 B，0444）＝备份不随沙箱目录丢失；随后 `rm -rf` 并同轮 `find` 复测匹配数 0。目录内的 `sandbox-key.txt`（0600 明文密钥）随之消失——租户密钥按 `api_key_hash` 单向存储，**该明文不可再取回**，日后要用这个租户得另建。
- **未执行（业主裁定，非疏漏）**＝沙箱租户 `121e4704…` 与 2 枚探针 Agent（`360fe2e4…`「M6 gate probe b」／`ecc3be6d…`「M6 gate probe c」）**整批保留在册**，等下一批一并清。裁定原因＝实测外键动作会把审计证据一起带走：`usage_events.tenant_id → tenants` 为 **ON DELETE CASCADE**，该租户名下正有 §28.1 自认的那笔越界真实厂商账行 `bff8707c…`（task `38aa1c9d…`／amd-tokenfactory／506 词元／charged `7688fa34`）；`tenants → agents/tasks`、`agents → tasks` 亦 CASCADE，`usage_events.task_id → tasks` 为 **SET NULL**。
- **下一批的前置判据（照此办理，勿凭记忆）**：删租户＝账行 `bff8707c` 同灭，现役 `/metrics` 的 `amd-tokenfactory × 7688fa34` 格由 1069 词元降为 563、总量 1249 降为 743、看板同日窗少 1 笔；只删探针 Agent＝任务行 `38aa1c9d` 消失而账行保留但 `task_id` 置空＝「账行指认在飞任务」那条关联在库里断链。两种形状都要先决定这笔账行的去留并先导留档（0444 落 `~/backups/hermes_live/`）再动手。
- **本轮副作用（现役行为变化，按删除后重取）**：订阅表现测 18 枚 Agent——**7 枚**的租户各持 1 条 approved 订阅在册，**11 枚**的租户 0 条；探针 `360fe2e4…`／`ecc3be6d…` 属后者（原先靠被删的 `1146ac8f…`），再拿它们过准入闸即 403。M6 §28 那句「回填后 8 条 Agent 全 `allow/within_quota`」是按当时的订阅状态取证的读数，本轮不复算、也不因这次删除改判它；被删行只系租户 `121e4704…` 名下这 2 枚，M6 的回填行 `dde4fa4d…` 所系的 `ab1061f4…` 名下 Agent 仍在 approved 侧。
- **边界现值**：本轮生产库写入＝**1 条 DELETE（业主点名）**，其余为只读；真实厂商请求 0 次、生产迁移 0 次（head 仍 `20261219_017`）、Git 写入 0 次。

## 30 N-7 复测与 §28 登记句的归位（业主 12-20 06:2x 令＝重贴 §28 的 N-7 段正文＋「处理」）

- **指令解读**：重贴那段是 §28 现役装载轮对新缺陷 N-7 的登记句，句末「修法候选（worker 侧统计口／共享计数存储／落账时同步给 api）＝待业主裁，本轮 0 行代码改动」只描述 M6 那一批当时的状态。N-7 已在 §29 修复轮选定「派生自账表」并落地、装载现役（§29.3／§29.6），那三枚候选是被否项。故本轮不重复实施，只做只读复验，并把该段里如今已不成立的两句归位。
- **现役现测（12-20 06:3x，全只读）**：现役 api 镜像 `6e85028f42f9`／worker `2d1a2ae9e5a6`，两容器自 05:20:24 起持续运行＝装载后重启 0 次。`GET /metrics` 的 `hermes_usage_*` 数据行 **4 行**（两族 `# TYPE` 头在册）＝`amd-tokenfactory × 7688fa34…` 1069 词元／1 最小币单位、`openrouter × unlisted` 180／0；与同库账表只读聚合逐值相同（分组行数 10＋1，`usage_events` 共 11 行／1249 词元）。§28 那句「已有真实落账后现役 `/metrics` 的 `hermes_usage_*` 仍 0 行」在现役这一代不再成立。
- **「计数是进程内存量、重启清零」的归位**：两枚用量数在抓取时按账表现算，不再取自任何进程内存，05:20 那次重建本身就是证据。`app/observability.py` 的 `_counters` 仍在册，但现役 `/metrics` 只有 `hermes_http_requests_total`／`hermes_http_request_seconds_sum` 两族 HTTP 指标由它供给（中间件在 api 进程自增），与用量无关——该句的适用范围收缩到这一族。
- **多副本一致性（补 §29.8「尚未验证」第一格）**：结构证据＝用量行出自同一条按「厂商 × 计费产品」分组的聚合，各副本读同一批账行；本轮现测＝同一 api 连读两次、用量行归一化后摘要同值（两次读数，摘要前缀 `32d4557d`），并在 api 容器内另起**独立第二进程**直调 `usage_counter_series`，返回的两组标签与数值与 `/metrics` 逐值一致。仍未做＝真起第二副本取数；`hermes_http_*` 两族在多副本下仍是各进程独立量，需采集侧求和。
- **仓内用例覆盖（补 §29.8 与 §28 那句「只覆盖同进程读数」）**：§29.4 已把 `tests/test_usage_events.py` 的计数器节改为经 `/metrics` 端点读数，并在 `tests/test_postgres_paths.py` 的提交／回滚节补了降级行分组。仍缺一格＝「写入方与读取方分属两个进程」的仓内用例：本轮以现役容器内独立进程取证替代，**该用例未编写、未运行**（测试编写与执行本轮未点名，按 NOT EXECUTED（尚未执行）记）。
- **仍成立的偏差（登记，不动工）**：worker 对外的 8000 口声明来自 `Dockerfile:23` 的 `EXPOSE 8000`，api 与 worker 共用同一构建阶段故一并继承；worker 实际命令是 celery，容器内仅 Docker 内嵌 DNS（`127.0.0.11:45961`）在听，从 api 容器拨 `worker:8000` 与 `worker:8001` 均 `ConnectionRefused`。采用账表派生后 worker 侧不再需要统计口，这条只剩误导性元数据；消除它要拆构建阶段并重建现役镜像，功能收益为零、且改动不入现役即与运行代分叉，按「补先前量该不该补」处理＝登记为配置偏离，本轮 0 行代码改动。
- **本轮写入面与边界**：写入只有本档这一节纯尾追加（写前 0444 副本落 `~/backups/hermes_marketplace_plan/`）。Git 写入 0、生产迁移 0（head 仍 `20261219_017`）、生产库写入 0（复测后 `usage_events` 仍 11 行、`model_providers` 仍 6 行、`quota_policies` 仍 0 行）、真实厂商请求 0、现役容器重启 0、pytest 与门禁 0 次（全套现值沿用 §29.5 的 290 过／9 跳／0 红，本轮未重跑）。

## 31 Web 端产物基址重建与广场三块界面落地轮（业主 12-20 07:0x 令＝「点名2点执行」）

### 31.1 点名范围与本节边界

业主点名的两项＝① 按固定口径带部署变量 `VITE_API_URL`（前端构建期的接口基址变量）指向 `http://127.0.0.1:18801` 重建 `web/dist`（只改产物，不动后端）；② 立项实施「订阅申请／审批／配额」这三块管理界面。本节之外的动作一律未获授权：生产库迁移、现役容器重建、版本库写入（Git add／commit／push）、生产数据写入、真实厂商请求本轮各 0 次；测试与门禁的执行本轮未点名，按 §31.7 记 NOT EXECUTED（尚未执行）。

### 31.2 第 1 项：产物基址重建

- **口径**：接口基址是**构建期内联**进产物的（`web/src/shared/api/http.js` 读 `import.meta.env.VITE_API_URL`，未设时回落 `http://localhost:8000`）。因此改基址只能重新构建，改运行环境无效；反过来，现役 `web` 容器对 `./web/dist` 是**只读 bind mount（宿主目录挂载）**，换产物即换伺服内容，不需要重建容器。
- **实际执行**：只跑了一次 `npm run build`（Vite 6.4.6＋React 18.3.1，四入口＝说明页／`admin`／`tenant`／`marketplace`），构建命令带上了该变量。
- **改前留档**：旧整份 `dist` 以 0444 只读副本落在仓外 `/media/wanglin/Elements SE/qoder-tmp/hermes-web-dist-pre-20261220-072224/`（10 份文件／225 KB），回退＝整份拷回。
- **判据读数（07:5x 现测）**：产物公共块 `shared-CurXu9Fx.js` 内 `127.0.0.1:18801` 命中 **1 处**，全部五份 JS 内 `localhost:8000` 命中 **0 处**；四个入口 `curl` 全 200；`hermes-oc-web-1` 仍 `Up 22 hours (healthy)`、端口映射仍是 `127.0.0.1:5173->80/tcp`＝容器与端口未动；伺服中的产物名与新构建产物名一致。
- **入库判定**：`.gitignore:7` 管住 `web/dist/`＝产物不入库（按既定口径，被忽略件一律不提交）；本轮新增的三份前端源码件与改动同样**全未提交**，与既有未提交的 `web/src/admin/UsageBoard.jsx` 同批。
- **持续集成侧连带事实**：`.github/workflows/ci.yml` 的 `frontend` 作业跑 `npm ci` ＋ `npm run build`，且**不带**该变量；构建本身不联网取后端，故持续集成作业能过，但其产物里的基址是回落值 `localhost:8000`——本机这份产物的基址只在宿主重建时生效，两者不是同一份产物。此条属配置链缺口登记，本轮未动该作业定义件。

### 31.3 第 2 项：三块界面的落地清单

- **新建**：`web/src/admin/Subscriptions.jsx`（管理员「订阅审批」节）、`web/src/admin/Quotas.jsx`（管理员「配额上限」节）、`web/src/tenant/Marketplace.jsx`（租户工作台「模型广场与订阅」节）。
- **修改**：`web/src/shared/api/admin.js`（补广场端点：产品清单、订阅列表／判定、配额 读／写／撤销）、`web/src/shared/api/tenant.js`（补租户侧三枚：可见产品、我的订阅、提交申请）、`web/src/admin/labels.js`（纯尾追加订阅状态含义、订阅字段说明、配额字段说明三张表）、`web/admin/main.jsx`、`web/tenant/main.jsx`（挂载与文案）。
- **接线覆盖面变化**：管理员侧此前只接广场 18 枚接口里的 1 枚（用量汇总），本轮接上读面全量与「判定／设上限／撤销」三枚写面；租户侧接上「可见产品／我的订阅／提交申请」三枚。仍未接＝商品上架与发布范围的管理界面（此前发现的第四块缺口，本轮未点名）。
- **写进界面的后端语义**（逐条源码核对，非页面自造）：配额一行＝「租户 × 产品 × 统计窗口」唯一，提交是**整行覆盖**，未填维度被写成不限而非保留原值；留空（不限）与 0（封死该窗口）是两种答案；判定用「大于等于即拒」，等于上限那次已被拒；请求数维含在途任务、词元与金额维只累加已落账行；未配单价的调用不计金额，故金额维拦不住免费产品；订阅一（租户 × 产品）只有一行，驳回后重提＝重开为待审批，已定案行不再提供改判入口。

### 31.4 真机验证读数（无头 Chrome（谷歌浏览器无界面模式）经 Chrome DevTools Protocol（浏览器开发者工具调试协议）驱动点击，页面 `http://127.0.0.1:5173`）

- **管理员侧（已定案分支）**：读到 16 个租户／1 个产品（AMD TokenFactory GLM-5.3-Flash，启用、未配单价、发布给全体租户）；订阅筛选从默认「待审批」切到「全部申请」后渲染 7 张卡，其中「已通过（该租户可调用该产品，仍受配额上限约束）」7 处、「这一条已定案，页面不再提供改判入口」7 处、可点的判定按钮 **0** 枚。
- **管理员侧（配额表单客户端拦截）**：选好租户与产品后三维全留空提交 → 状态行给出「三个上限全部留空＝这一行什么都不拦，后端会直接返回 422……此请求未发送」，表单未关闭；`-1` 与 `1.5` 两次提交被 `<input type=number min=0 step=1>` 的原生约束拦下（`validity.badInput` 读数均为 false，即未进入脚本分支）——因此本轮撤回了自己加的 `badInput` 冗余守卫，避免不可达死码。
- **写路径对现役库 0 次执行**：交互前后同轮复测 `quota_policies` 仍 **0 行**、订阅仍 **7 行且状态全为 approved**、判定者标签集合未变（`admin:b189522e668f`／`admin:m4-close-backfill`／`admin:m6-load-backfill`）。
- **取证通道的一条更正（登记，不作已通过依据）**：该调试协议的网络事件通道本轮**未记到任何** `/v1/admin` 请求——连必然触发读取的筛选切换也没记到，负控制不成立，故**不得**用它宣称「页面未发写请求」；上面那句结论的依据换成库内行数与状态集合的前后对撞。
- **一次性自检页的清理**：为把密钥注进 `sessionStorage`（浏览器会话存储）而临时放进 `dist` 的引导件与密钥文本件已物理删除，同轮 `find` 复测归 0；删除后 `curl` 该路径仍返回 200 属 nginx 的单页应用回落（回 `index.html`），非密钥残留，已用容器内目录清单与宿主 `find` 两把尺确认。密钥全程未进入任何输出。
- **租户侧＝只验到未授权态**：小节已挂载、标题在册、错误行显示「读取可申请的产品未授权（HTTP 401）」。原因＝手头没有可用租户密钥（租户密钥只在创建那一刻明文显示一次），而新建租户属生产库写入、本轮未获授权。**有数据分支（产品卡、申请按钮状态随状态变化、提交后的 201／200 两条文案）＝未验证**。

### 31.5 对既有裁定的覆盖申报（可一键否决）

本档 §27.2 那条 12-18 裁定写的是「租户侧接口的落地范围＝只建接口，不建租户前端页」。本轮 §31.3 第 3 项里「租户工作台『模型广场与订阅』节」直接落在租户前端，构成对该裁定的覆盖，来源是业主 07:0x 点名第 2 项时明确写了「订阅申请」。若业主要收回租户侧页面，回退动作只有一处＝撤掉 `web/tenant/main.jsx` 里 `<Marketplace reloadSeq={reloadSeq} />` 的挂载并重建产物；管理员侧两块不受影响。

### 31.6 本轮新增登记的事实与配置偏离

- **历史回填行的 `decided_by` 不是密钥指纹**：现测三枚值里有两枚是 `admin:m4-close-backfill`、`admin:m6-load-backfill` 这样的脚本自写标签，只有 `admin:b189522e668f` 符合代码口径（管理员密钥 SHA-256（安全散列算法 256 位）前 12 位）。据此把 `web/src/admin/labels.js` 的 `SUBSCRIPTION_FIELD_HINTS.decided_by` 写成「看到非 12 位十六进制的值就说明它不是页面点的判定」，不做统一、不回改数据。
- **调用闸门开关在本页不可观测**：订阅与配额是否真正拦调用受 `MARKETPLACE_GATE_ENABLED`（模型广场调用总闸，默认 true）控制，现役该值来自仓外 `~/.hermes-oc/deploy.env`，接口与页面都不回该值。配置链三层＝源（仓外 env）＋运行时（api／worker 两进程读同一 env 文件）＋校验缺口（页面读不到、仓内无对账件）。本轮只登记，未加观测端点。
- **管理员鉴权失败限流是本轮实测约束**：按客户端地址计数（`AUTH_ADMIN_FAIL_LIMIT=10`／60 秒窗口），故验证改为「先单次 `curl` 验通密钥、再只加载一次页面」；全程 0 次 401、页面内无限流提示。

### 31.7 NOT EXECUTED（尚未执行）与遗留

- 未执行＝订阅判定／配额写入／配额撤销／租户提交申请四条**写路径**（对现役库 0 次）；租户侧有数据分支的真机验证；全套 pytest 与门禁本轮 0 次（现值沿用 §30 的 290 过／9 跳／0 红，其后树又变，属现况未跑）；版本库写入 0 次；现役容器重建 0 次（本轮只需换产物，端口与容器未动）；真实厂商请求 0 次；商品上架／发布范围的管理界面（第四块缺口，未点名）；租户侧用量读数（`/v1/marketplace/usage`）界面。
- 待业主后续点名＝是否把本轮三份新前端源码件与改动一起提交；是否在持续集成作业的 `frontend` 步补构建期基址口径；是否收回租户侧页面（§31.5）。

- **§31.7 那句「版本库写入 0 次」的适用时点**：写作本节时确实 0 次；随后业主 12-20 07:4x 点名「把本轮三份新建和五份改动的前端源码件一起提交」，据此提交了一次，范围为 `web/` 下 5 份改动件＋本轮 3 份新建件，另加第 9 份＝`web/src/admin/UsageBoard.jsx`（12-20 03:0x M5 轮建、此前未入库，因点名清单里的 `web/admin/main.jsx` 已引用它，不带会打断持续集成的前端构建；该件是否并入经业主裁定后带上）。提交后同轮复测＝`web/` 未提交面归 0、HEAD 版九份件的相对引用逐条在树内命中 0 缺件；推送 0 次（未被点名）；提交号不写入本档。其余各档（生产迁移／现役容器重建／真实厂商请求／pytest 与门禁）本轮仍 0 次。

## 32 网页端广场集成调试轮（业主 12-20 07:4x 令＝「看下目前的web端是否集成了marketplace，网页端调试」，全轮只读）

### 32.1 取证尺与可信度

本轮不用 §31.4 记过的调试协议网络事件通道（该通道负控制不成立）。改用**页面内 `fetch` 包装尺**：在文档创建前注入脚本，记录每一个含 `/v1/` 的请求（方法、路径、是否带凭据、响应状态码）。负控制＝带 Key 那一轮该尺抓到 13 枚请求读数（含每节各自的读取），说明尺在吃得到流量；因此「写请求计数 0」这类结论本轮可用。原始日志已归档，本轮**产品代码 0 行改动、写接口 0 次调用**。

### 32.2 集成面清单（后端 18 枚广场接口 × 前端四入口，实测）

| 入口 | 页面标题层 | 实际发出的广场请求（状态码） | 结论 |
|---|---|---|---|
| `/marketplace/` | `H1:模型广场` | `GET /v1/marketplace/catalog` 匿名 200 | 已集成（只读目录，渲染 1 张产品卡；页内无下单／申请／改价按钮，按钮只有「重新读取目录」） |
| `/admin/` | 另有 `H2:用量看板`、`H2:订阅审批`、`H2:配额上限` | `GET /v1/admin/marketplace/usage-overview?period=day`、`GET /v1/admin/marketplace/subscriptions?status=pending`、`GET /v1/admin/marketplace/quotas`、`GET /v1/admin/model-products` 各 200 | 已集成（用量看板 2 张卡；订阅审批 0 张卡＝默认筛「待审批」而库里 7 条全为已通过；配额上限 0 张卡＝表内 0 行） |
| `/tenant/` | `H2:模型广场与订阅` | `GET /v1/marketplace/offerings` 匿名 401、`GET /v1/marketplace/subscriptions` 匿名 401 | 已挂载并正确显未授权态（本机无可用租户密钥），产品卡 0 张 |
| `/`（说明页） | 三张入口卡 | 不发 `/v1/` 请求 | 已列出 `/admin/`、`/tenant/`、`/marketplace/` 三链，广场入口可发现 |

- **已接线 11 枚／未接线 7 枚**（按 `app/routes/marketplace.py` 的 18 枚装饰器逐条对撞）：未接线的全部落在**商品名册维护与发布范围**＝`POST /v1/admin/model-products`、`GET`／`PATCH`／`DELETE /v1/admin/model-products/{product_id}`、`GET`／`PUT /v1/admin/model-products/{product_id}/publications`，另加租户侧 `GET /v1/marketplace/usage`（M5 轮建的接口，界面仍未接）。也就是说**能在页面上看产品、审订阅、设上限，但不能建产品或改发布范围**。
- 前端搜索尺（只读）：`web/src/` 内除本页文案外，对 `model-products` 只有 `listModelProducts()` 一处 `GET`、对 `publications` 与 `marketplace/usage` **零命中**，与上表一致。

### 32.3 本轮新发现的三处网页端缺陷与一处澄清（只登记，未动工）

1. **管理端无 Key 时自己打满鉴权失败额度**（承重缺陷，本轮实测复现两次）。`web/src/shared/api/admin.js` 的 `call()` 恒传 `token: readAdminKey()`，而 `http.js` 的 `send()` 只在 token 非空时才加 `Authorization` 头；各小节（含本轮新增的用量看板／订阅审批／配额上限）的挂载副作用没有「有没有 Key」这道闸，于是**没填 Key 打开页面就会发一轮匿名请求**。实测读数＝该轮 12 枚请求 → **10 枚 401 ＋ 2 枚 429**；按地址计数的管理员失败额度（默认 10 次／60 秒窗口，取值来自 `app/config.py`，部署变量未覆盖）随即把**接下来窗口内带正确 Key 的请求全部打成 429**——本轮第一次跑就撞上：静置前的带 Key 12 枚读数全为 429，静置 66 秒后同一批读数全部转 200。页面此时给出的自述仍是「读取总览未授权（HTTP 401）：Key 无效或不属于本页面所需的身份」，未把 429 说成限流，读的人会误判成密钥错。修法方向（未实施）＝各小节加载前先判 `readAdminKey()` 是否为空，无 Key 直接显未授权空态而不发请求；并把 429 的文案单列为「失败次数过多，等待限流窗口滑走」。
2. **同一页重复拉取租户清单**：一轮带 Key 加载里 `/v1/admin/tenants` 命中 **4 次**（用量看板、订阅审批、配额上限、租户管理各拉一份），`/v1/admin/overview` 等其余各 1 次。属可合并的公共读取，非功能缺陷。
3. **四入口同源 ⇒ 密钥在浏览器会话存储里对全部入口可见**：`admin_key` 落在 `http://127.0.0.1:5173` 的 sessionStorage，同源下的只读广场页也能读到该键（本轮实测读数＝该页可见键存在，但它的目录请求仍是**匿名**发出，说明页面没有使用它，行为正确）。这是本地开发通道（单源多入口）的固有形状，非本页缺陷；若日后公网发布需按入口分源或改存内存。
4. 顺带澄清一格：`GET /v1/agents/model-providers` 无凭据 200 **不是鉴权缺口**——该路由只依赖数据库会话，`app/providers.py` 的 `provider_options()` 出参止于 `id`／`name`／`models`／`capabilities`／`enabled`，函数注释明写「这个载荷回答一次未认证的目录读取，故止步于选择项本身；端点、协议、凭据状态与降级链属于管理侧的出参模型」。

### 32.4 本轮边界

只读取证＋浏览器调试：Git 写入 0 次（本轮之前业主点名的两次提交不在本节点内）、生产库写入 0 次、写接口调用 0 次、真实厂商请求 0 次、现役容器与产物 0 改动（仍沿用 §31.2 重建后的产物）、pytest 与门禁 0 次。用完的无头浏览器实例与探针脚本按临时件清理，原始日志转 0444 归档。


## 33 管理页承重缺陷修复轮（业主 12-20 08:0x 裁定＝三项同批，先工作树修复＋针对性验证）

### 33.1 裁定与本轮射程

业主 08:0x 判定：网页端集成 PASS，但管理页存在需优先修复的承重缺陷（网页端行为 FAIL），三项按顺序作为同一批网页修复＝① 请求前置鉴权检查（没有 Key 不发管理员接口请求、页面直接显示未授权空态、不消耗后端失败额度）② 错误状态准确区分（401＝密钥无效或未授权，429＝请求受到限流，不得提示密钥错误）③ 减少重复请求（`/v1/admin/tenants` 四次重复读取收敛为一次共享读取）。本轮边界＝工作树代码＋一次本机前端产物重建（`web/dist` 是被版本库忽略的构建产物，站点容器只读挂载它，换产物即生效、不需重启）；Git 写入 0 次、现役容器 0 次、生产库 0 次、真实厂商请求 0 次、仓内测试与门禁 0 次（未点名）。

### 33.2 改件清单（7 份，全在工作树）

- `web/src/shared/api/admin.js`：`call()` 加前置鉴权短路——浏览器会话存储里没有管理员 Key 时直接返回本地错误，不发请求；新增提示文案常量供各节复用。
- `web/admin/main.jsx`：没有 Key 时七节一律不挂载，改显「未授权：这一页还没有填管理员 API Key」空态；租户清单上移到页面壳读一次再按属性下发；新增只刷租户清单的独立触发，点「刷新租户列表」不再带动全部小节重读。
- `web/src/shared/api/http.js`：`errorText()` 新增 429 分流文案，并给出等待秒数。Retry-After（建议重试间隔）响应头在跨源页面里读不到（后端没有设置允许暴露的响应头清单），所以秒数从后端正文取。
- `web/src/admin/Tenants.jsx`、`web/src/admin/UsageBoard.jsx`、`web/src/admin/Subscriptions.jsx`、`web/src/admin/Quotas.jsx`：删掉各自的租户清单读取，改吃页面壳下发的同一份。

### 33.3 取证读数（无头 Chrome（谷歌浏览器无界面模式）＋页面内 fetch（网络请求）包装尺，接口基址 `http://127.0.0.1:18801`）

尺子可信度：同一把尺在改前产物上量到 12 枚管理员请求、在改后带 Key 首轮量到 10 枚，因此「0 枚」是读数而不是量不到。

| 判据 | 改前（业主覆盖前的现役产物） | 改后（本轮重建的产物） |
| --- | --- | --- |
| 无 Key 打开 /admin/ 的管理员请求数 | 12 枚（10 枚 401＋2 枚 429） | 0 枚 |
| 无 Key 时的页面形状 | 六节各一行红色「读取…未授权（HTTP 401）：Key 无效」 | 一节未授权空态，红色错误行 0 条 |
| `/v1/admin/tenants` 一轮次数 | 4 枚 | 1 枚（页面壳） |
| 带 Key 首轮总请求 | 13 枚 | 10 枚，全部 200 |
| 租户下拉可用项（用量看板／配额上限） | 各节自读 | 同一份，两处各 17 项（16 个租户＋「全部租户」） |
| 挂载后中途清空输入框再切窗口 | 该动作新增 1 枚匿名请求 | 该动作新增 0 枚，并显本地拦截提示 |
| 401 文案 | 「未授权（HTTP 401）：Key 无效或不属于本页面所需的身份」 | 同值（伪造 Key 轮 9 枚 401 命中） |
| 429 文案 | 同一句「未授权…Key 无效」，限流期误导 | 「读取…被限流（HTTP 429）：这不是密钥无效或未授权……约 53 秒后重新点「刷新」即可」＋后端原文 |

429 轮的制造方式＝对管理员接口连发 12 次伪造 Key（后端第 11 次起返回 429，正文写明 60 秒窗口与两个上限参数），再用真 Key 打开页面；窗口滑走后复测恢复 200，本机限流额度未被本轮代码改动。

### 33.4 对照与回退

改前对照取自在产物被本轮覆盖之前跑的读数，构建前另存一份 `dist-pre-webfix` 副本作回退锚（都在临时盘，不进版本库）。撤销本轮＝按 `git diff -- web` 反向落回（代码全在工作树、未提交），或把 `web/dist` 还原到本轮前副本；两种方式都不需要重启容器。

### 33.5 登记未改（按业主 08:0x 射程，本节点只登记不动工）

1. 独立问题：租户工作台 `/tenant/` 的广场两节（可申请产品、我的订阅）在没有 Key 时仍各发 1 枚匿名请求并收 401（实测 2 枚），与修复①同类；点名的是管理员侧，故不改。
2. 独立问题：`web/tenant/main.jsx:24` 对任何非 2xx 一律显示「租户 API Key 无效，无法读取 Agent」，限流期同样误导。
3. 后续阶段事项：剩余 7 枚未接线的管理员广场接口，按裁定本轮不补。
4. 待业主点名：§32 台账正文仍未提交，也没有并入本轮任何动作；是否单独提交由业主另裁。

### 33.6 NOT EXECUTED（尚未验证）

仓内自动化测试（pytest）0 次、门禁脚本 0 次、代码检查 0 次、Git 写入 0 次、现役容器重启 0 次、生产库写入 0 次、真实厂商请求 0 次。本轮只证明上表的浏览器判据，不代表仓内测试通过；管理页七节的写入类按钮（新建／停用／删除租户、审批、设上限）本轮未点，改动只涉读取路径与文案。
