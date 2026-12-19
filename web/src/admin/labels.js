export const OVERVIEW_LABELS = {
  tenant_count: "租户总数",
  agent_count: "Agent 总数",
  running_tasks: "运行中的任务",
  queued_tasks: "排队中的任务",
};

export const OVERVIEW_HINTS = {
  tenant_count: "数据库里登记的租户数，含已停用；0 表示还没有租户。",
  agent_count: "所有租户名下的 Agent 总数；0 表示还没有租户创建 Agent。",
  running_tasks: "状态为 running 的任务数；0 表示此刻没有任务在 Worker 里执行。",
  queued_tasks: "状态为 queued、等待 Worker 领取的任务数；0 表示队列为空。",
};

export const RUNTIME_STATUS_LABELS = {
  healthy: "健康（能连上 OpenCode 并列出会话）",
  unavailable: "不可用（OpenCode 请求失败）",
  unconfigured: "未绑定（还没有登记工作区与 OpenCode 地址）",
};

export const WORKSPACE_CONSISTENCY_LABELS = {
  consistent: "一致（OpenCode 记录与 Hermes 请求同一路径）",
  mismatch: "不一致（需要核对两边的挂载点）",
  unverified: "未验证（OpenCode 还没有这个会话的读数）",
};

export const WORKSPACE_EVIDENCE_LABELS = {
  registered_workspace: "后台登记的工作区相对路径",
  workspace_root_configured: "OPENCODE_WORKSPACE_ROOT 的配置写法（API 容器内的挂载点）",
  workspace_root_absolute: "API 容器内的 OPENCODE_WORKSPACE_ROOT",
  host_workspace_path: "该相对路径在 API 容器中的实际目录",
  host_workspace_exists: "实际目录是否存在",
  opencode_workspace_mount: "OPENCODE_WORKSPACE_MOUNT（OpenCode 容器侧根路径）",
  session_id: "该 Agent 默认会话在 OpenCode 中的 ID",
  expected_session_directory: "Hermes 请求 OpenCode 使用的工作目录",
  observed_session_directory: "OpenCode 实际记录的工作目录",
  observed_server_directory: "OpenCode 服务自身上报的目录",
  project_id: "OpenCode 项目 ID",
  consistency: "一致性判定",
  consistency_detail: "判定说明",
};

export const PROVIDER_TOKEN_STATES = {
  true: "已配置（密钥已加密落库）",
  false: "未配置（Agent 侧也没有单独密钥时，调用该厂商会因无密钥失败）",
};

export const PROVIDER_ENABLED_STATES = {
  true: "已启用（可被 Agent 选为模型服务商）",
  false: "已停用（选中它的 Agent 调用会立即报 provider disabled；停用可逆，删除不可逆）",
};

export const PROVIDER_FIELD_HINTS = {
  id: "厂商标识，Agent 行里存的 model_provider 就是这个值。只能用小写字母或数字开头、后接小写字母／数字／下划线／短横线，最长 60 字符；格式不对后端返回 422，与已有行或内置厂商标识重名返回 409。创建后不可改，只能删掉重建，被 Agent 引用时删不掉。",
  name: "显示名，只在后台列表和租户侧选择器里给人看，不参与任何匹配。留空时后端按厂商标识显示，超过 200 个字符会被 422 拒绝。",
  base_url:
    "厂商 API 根地址。后端在它后面拼的路径由上面的协议决定：openai-chat-completions 拼 /chat/completions 与 /embeddings，anthropic-messages 拼 /v1/messages（该协议没有向量接口，拿它存记忆向量会被直接拒绝并点名改用 EMBEDDING_* 三键）。必须是 http 或 https 且带主机名，不能内嵌账号密码，否则后端返回 422；末尾多余的 / 会被自动去掉。这里只做格式校验、不探测连通性，域名写错要等到任务真正调用时才以连接失败暴露。平台默认行留空即可，运行时会改用部署变量 OPENAI_API_BASE。",
  protocol:
    "线上协议适配器名称，决定请求体的形状与拼接路径。候选项实时取自 /v1/admin/model-providers/protocols 接口，页面不写死清单；填一个没有适配器的值，后端返回 422 并列出已注册的协议名。",
  api_token:
    "该厂商的 API Key。保存时在后端加密落库，接口只回「密钥是否已配置」这个布尔，任何读取都不会再回明文；编辑时留空表示保留已存的 Key。部署未配置 MODEL_CREDENTIAL_ENCRYPTION_KEY 时，保存密钥会返回 503。",
  clear_api_token:
    "勾选＝删掉已存的厂商级 Key，保存后密钥状态回到「未配置」，没有单独配密钥的 Agent 调用该厂商会失败。平台默认行的 Key 来自部署变量 OPENAI_API_KEY，后端不允许清除，勾选后保存会返回 422。",
  models:
    "该厂商可用型号 ID 的有序清单，后台和租户侧能选到哪些型号全部由它派生。空白项后端会剔除；一个都不填时该厂商标不出任何型号，内置行会在下次列表读取时被重新灌回代码默认清单。",
  capabilities:
    "能力声明，字符串列表，当前真正参与判定的只有 chat 与 embedding（对应后端三处调用点）。它是白名单但不写就是没描述：留空＝该行未声明，调用照常放行（存量行与只靠 EMBEDDING_* 三键的向量路径都靠这条兜底）；一旦填了，缺被调用的那个能力会在发出任何网络请求之前被拒——同步任务接口返回 422 并点名该行声明了什么，流式接口以 error 事件帧回，后台任务则把该次尝试记为失败并写明原因；降级备选里缺 chat 的行不进请求，只在尝试记录里记 skipped。除这两值外的字符串只作运营标注，不参与判定。",
  reasoning_model_pattern:
    "判定「哪些型号接受高推理参数 reasoning_effort」的正则：型号名匹配上才下发该参数，否则自动剔除。留空表示这家厂商一律按模型默认推理。正则写错后端返回 422 并附解析错误。",
  default_model:
    "该厂商的兜底型号：任务降级到本厂商、而原型号不在它的清单里时改用这一个。留空时降级链会跳过本厂商，并在尝试记录里写明 no model mapping exists。建议从上面的型号清单里挑一个，否则填了也进不了模型目录。",
  fallback_providers:
    "失败降级的顺序清单：前一家失败就按顺序试下一家，位置即优先级，可用上移／下移调整。候选项是已存在的厂商标识。包含自身返回 422，引用不存在的标识同样返回 422；被引用的厂商停用时那一次尝试记为 skipped。仍被别行当作备选的厂商删不掉，后端返回 409 并点名是哪几行。",
  runtime_provider_ref:
    "运行时层（OpenCode）的供应商标识。它与本页的平台层厂商是两层不同的东西、互不引用：这里填的应是 OpenCode 侧配置文件里登记的 provider 名。留空则改用部署变量 OPENCODE_PROVIDER 的值。填错在本接口不会报错，但运行时首次拨号会失败。",
  enabled: "本行是否启用。停用是可逆操作，任务侧调用会立刻报 provider disabled；删除不可逆，且被 Agent 引用时后端会返回 409 并点名占用数。",
};

export const TENANT_STATUS_LABELS = {
  active: "启用中（该租户的 API Key 可以正常调用租户接口）",
  suspended:
    "已停用（该租户密钥调租户接口返回 401；管理员 Key 一律不能代打租户接口，停用可逆，重新启用即恢复）",
};

export const TENANT_FIELD_HINTS = {
  name: "租户显示名，1～200 个字符，只做展示、不参与任何匹配；留空或超长后端返回 422。",
  api_key:
    "租户 API Key 由管理员在这里自己填（16～128 个字符），不是后端生成。库里只存它的 SHA-256 哈希，创建成功后这一段明文是最后一次显示，关掉表单或刷新页面都再也取不出来；与其他租户的 Key 重复时后端返回 409。",
  concurrency_limit:
    "该租户同时可提交的任务数上限：库里状态为排队中或运行中的任务数达到这个值时，新的任务提交被拒并返回 429（Tenant concurrency limit exceeded）。取值 1～10000，新建默认 100。",
  api_key_mask:
    "后端只回 SHA-256 哈希的前 8 位，用来比对「这个租户的 Key 是不是我以为的那把」，无法还原成明文。这把 Key 只在租户自己的工作台页面填写，管理员后台不再代它调用租户接口。",
};

export const TENANT_DEPENDENT_LABELS = {
  agents: "Agent 数",
  tasks: "任务数",
  files: "文件资产数",
  memory_entries: "长期记忆条数",
  memory_sessions: "记忆会话数",
};

export function tenantDependencyCounts(detail) {
  const counts = {};
  for (const match of String(detail || "").matchAll(/([a-z_]+)=(\d+)/g)) {
    counts[match[1]] = Number(match[2]);
  }
  return counts;
}

export function emptyTenantForm() {
  return { mode: "create", tenantId: "", name: "", api_key: "", concurrency_limit: 100 };
}

export function tenantFormFromRow(row) {
  return {
    mode: "edit",
    tenantId: row.id,
    name: row.name || "",
    api_key: "",
    concurrency_limit: row.concurrency_limit,
    status: row.status,
    keyMask: row.api_key || "",
  };
}

export function emptyProviderForm() {
  return {
    mode: "create",
    providerId: "",
    name: "",
    base_url: "",
    protocol: "",
    api_token: "",
    clear_api_token: false,
    models: [],
    capabilities: [],
    reasoning_model_pattern: "",
    default_model: "",
    fallback_providers: [],
    runtime_provider_ref: "",
    enabled: true,
    tokenConfigured: false,
  };
}

export function providerFormFromRow(row) {
  return {
    mode: "edit",
    providerId: row.id,
    name: row.name || "",
    base_url: row.base_url || "",
    protocol: row.protocol || "",
    api_token: "",
    clear_api_token: false,
    models: [...(row.models || [])],
    capabilities: [...(row.capabilities || [])],
    reasoning_model_pattern: row.reasoning_model_pattern || "",
    default_model: row.default_model || "",
    fallback_providers: [...(row.fallback_providers || [])],
    runtime_provider_ref: row.runtime_provider_ref || "",
    enabled: Boolean(row.enabled),
    tokenConfigured: Boolean(row.api_token_configured),
  };
}

export const USAGE_PERIOD_LABELS = {
  day: "自然日（本机时区零点到次日零点）",
  month: "自然月（本月一号零点到下月一号零点）",
};

export const USAGE_LABELS = {
  product_name: "产品",
  currency: "币种",
  tenant_name: "租户",
  calls: "调用数",
  input_tokens: "输入词元",
  output_tokens: "输出词元",
  total_tokens: "总词元",
  priced_calls: "已定价调用",
  cost_minor_units: "金额",
  calls_without_cost: "未记账调用",
  tokens_without_cost: "未记账词元",
  avg_latency_ms: "平均耗时",
  p50_latency_ms: "中位耗时",
  p95_latency_ms: "95 分位耗时",
  fallback_attempts: "降级重试次数",
  calls_with_fallback: "发生降级的调用",
  answered_by_other_product: "由别的产品应答",
};

export const USAGE_HINTS = {
  product_name:
    "这一格归属的产品＝账行的记账产品（charged_product_id，网关没判定时回落到应答产品）；写「未列入名册」＝这笔调用没有任何产品条目覆盖。",
  currency: "该产品配置的计价币种。金额是最小货币单位，USD 下 1＝0.01 美元；产品已删除时币种为空，金额只剩数值。",
  tenant_name: "这一格用量归属的租户。",
  calls: "该窗口内 usage_events 的账行数：一次调用一行，同一笔调用的重试不另计。",
  input_tokens: "厂商上报的输入词元合计；厂商没报数时记 0，这不等于没有消耗。",
  output_tokens: "厂商上报的输出词元合计；口径同上。",
  total_tokens: "这一格全部账行的总词元之和，也是 /metrics 里 hermes_usage_tokens_total 的同一份来源。",
  priced_calls: "账行里已经算出金额的调用数。「调用数」减这一格＝未记账的笔数。",
  cost_minor_units: "只累加已定价的账行，单位是最小货币单位（配合「币种」读）。未定价的产品在这里是 0，不代表免费。",
  calls_without_cost:
    "金额没入账的调用数：产品没配单价，或厂商没报词元数。这一格不为 0 时，金额列读低是本页已声明的结果。",
  tokens_without_cost: "上面那些没记账的调用消耗的词元合计，用来说明金额列少算了多少流量。",
  avg_latency_ms: "这一格全部调用耗时的算术平均，单位毫秒。",
  p50_latency_ms: "把这一格的耗时排序后取第 50% 位置的那一次真实读数（最近秩，不做插值）。",
  p95_latency_ms: "同上取 95% 位置：这一格里 95% 的调用不比这个数更慢。",
  fallback_attempts:
    "同一笔调用额外拨了几次别家厂商（每行的 attempt_count 减 1 后求和）。一次降级只让这一格加 1，「调用数」不变。",
  calls_with_fallback: "「调用数」里发生过降级应答的有几笔。",
  answered_by_other_product:
    "应答产品的记账对象与本格不一致的账行数：配额扣在请求的那家、账记在应答的那家时，差额在这里显形。",
};

export function usageCellTitle(cell) {
  return [cell.product_name || "未列入名册的调用", cell.tenant_name || "租户已删除或未知"].join(" · ");
}

export const SUBSCRIPTION_STATUS_LABELS = {
  pending: "待审批（租户此时调用该产品会被拒，返回 403）",
  approved: "已通过（该租户可调用该产品，仍受配额上限约束）",
  rejected: "已驳回（调用该产品会在发出请求前被拒；租户重新提交可回到待审批）",
};

export const SUBSCRIPTION_FIELD_HINTS = {
  decided_by:
    "接口原样返回的判定者标识。经本页面判定的一律是管理员密钥的 SHA-256 指纹前 12 位（形如 admin:xxxxxxxxxxxx），不是密钥明文；换一把管理员 Key 后这个值会变，两个不同的管理员 Key 在这里也无法区分。历史回填行是当时脚本直接写入的自由标签，不是密钥指纹，看到非 12 位十六进制的值就说明它不是页面点的判定。",
  created_at: "后端按 UTC 存时间、接口不带时区后缀，这里是接口原样读数，未换算成本机时区。",
};

export const QUOTA_FIELD_HINTS = {
  tenant_id:
    "上限归属的租户。库里没有这个租户行时后端返回 422 并点名它不在 tenants 表里；停用租户不会连带删掉它的上限行，重新启用后原上限继续生效。",
  product_id:
    "上限归属的产品，取值来自模型广场名册。产品停用或删除后这行仍在库里，但该产品不再被判定，实际效果是该窗口不拦——要收口请到这里撤销这一行。",
  period:
    "统计窗口，与用量看板用的是同一个窗口口径：自然日按后端容器本机时区的零点起算（不是浏览器时区，容器为 UTC 时即 UTC 当日），自然月按该时区本月一号零点起算。同「租户 × 产品」的日窗与月窗各能有一行，两行同时判定，任一维先越线就先拒。",
  max_requests:
    "该窗口内最多记几次调用。留空＝这一维不限；0＝一点都不给，该窗口内每次调用都被拒（HTTP 429）。判定按「已落账＋在途」的合计，等于上限即算越线，不是最后一次放行。",
  max_total_tokens:
    "该窗口内词元合计的天花板，口径与用量看板的「总词元」同源，且只累加已落账的行——在途任务还没报数，不计入这一维。留空＝不限；0 同样封死该窗口。厂商未报数的调用在此按 0 计，所以这一维拦不住不计词元的调用。",
  max_cost_minor_units:
    "该窗口内金额的天花板，按产品币种的最小货币单位计（USD 下 100＝1 美元）。未配单价的调用不计金额，因此这一维拦不住免费产品；要限流请用请求数或词元数。",
};
