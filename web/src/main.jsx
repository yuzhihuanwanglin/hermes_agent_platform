import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";

const api = import.meta.env.VITE_API_URL || "http://localhost:8000";

const OVERVIEW_LABELS = {
  tenant_count: "租户总数",
  agent_count: "Agent 总数",
  running_tasks: "运行中的任务",
  queued_tasks: "排队中的任务",
};

const OVERVIEW_HINTS = {
  tenant_count: "数据库里登记的租户数，含已停用；0 表示还没有租户。",
  agent_count: "所有租户名下的 Agent 总数；0 表示还没有租户创建 Agent。",
  running_tasks: "状态为 running 的任务数；0 表示此刻没有任务在 Worker 里执行。",
  queued_tasks: "状态为 queued、等待 Worker 领取的任务数；0 表示队列为空。",
};

const RUNTIME_STATUS_LABELS = {
  healthy: "健康（能连上 OpenCode 并列出会话）",
  unavailable: "不可用（OpenCode 请求失败）",
  unconfigured: "未绑定（还没有登记工作区与 OpenCode 地址）",
};

const WORKSPACE_CONSISTENCY_LABELS = {
  consistent: "一致（OpenCode 记录与 Hermes 请求同一路径）",
  mismatch: "不一致（需要核对两边的挂载点）",
  unverified: "未验证（OpenCode 还没有这个会话的读数）",
};

const WORKSPACE_EVIDENCE_LABELS = {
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

const PROVIDER_TOKEN_STATES = {
  true: "已配置（密钥已加密落库）",
  false: "未配置（Agent 侧也没有单独密钥时，调用该厂商会因无密钥失败）",
};

const PROVIDER_ENABLED_STATES = {
  true: "已启用（可被 Agent 选为模型服务商）",
  false: "已停用（选中它的 Agent 调用会立即报 provider disabled；停用可逆，删除不可逆）",
};

const PROVIDER_FIELD_HINTS = {
  id: "厂商标识，Agent 行里存的 model_provider 就是这个值。只能用小写字母或数字开头、后接小写字母／数字／下划线／短横线，最长 60 字符；格式不对后端返回 422，与已有行或内置厂商标识重名返回 409。创建后不可改，只能删掉重建，被 Agent 引用时删不掉。",
  name: "显示名，只在后台列表和租户侧选择器里给人看，不参与任何匹配。留空时后端按厂商标识显示，超过 200 个字符会被 422 拒绝。",
  base_url: "厂商 API 根地址。后端在它后面拼的路径由上面的协议决定：openai-chat-completions 拼 /chat/completions 与 /embeddings，anthropic-messages 拼 /v1/messages（该协议没有向量接口，拿它存记忆向量会被直接拒绝并点名改用 EMBEDDING_* 三键）。必须是 http 或 https 且带主机名，不能内嵌账号密码，否则后端返回 422；末尾多余的 / 会被自动去掉。这里只做格式校验、不探测连通性，域名写错要等到任务真正调用时才以连接失败暴露。平台默认行留空即可，运行时会改用部署变量 OPENAI_API_BASE。",
  protocol: "线上协议适配器名称，决定请求体的形状与拼接路径。候选项实时取自 /v1/admin/model-providers/protocols 接口，页面不写死清单；填一个没有适配器的值，后端返回 422 并列出已注册的协议名。",
  api_token: "该厂商的 API Key。保存时在后端加密落库，接口只回「密钥是否已配置」这个布尔，任何读取都不会再回明文；编辑时留空表示保留已存的 Key。部署未配置 MODEL_CREDENTIAL_ENCRYPTION_KEY 时，保存密钥会返回 503。",
  clear_api_token: "勾选＝删掉已存的厂商级 Key，保存后密钥状态回到「未配置」，没有单独配密钥的 Agent 调用该厂商会失败。平台默认行的 Key 来自部署变量 OPENAI_API_KEY，后端不允许清除，勾选后保存会返回 422。",
  models: "该厂商可用型号 ID 的有序清单，后台和租户侧能选到哪些型号全部由它派生。空白项后端会剔除；一个都不填时该厂商标不出任何型号，内置行会在下次列表读取时被重新灌回代码默认清单。",
  capabilities: "能力声明，字符串列表，当前真正参与判定的只有 chat 与 embedding（对应后端三处调用点）。它是白名单但不写就是没描述：留空＝该行未声明，调用照常放行（存量行与只靠 EMBEDDING_* 三键的向量路径都靠这条兜底）；一旦填了，缺被调用的那个能力会在发出任何网络请求之前被拒——同步任务接口返回 422 并点名该行声明了什么，流式接口以 error 事件帧回，后台任务则把该次尝试记为失败并写明原因；降级备选里缺 chat 的行不进请求，只在尝试记录里记 skipped。除这两值外的字符串只作运营标注，不参与判定。",
  reasoning_model_pattern: "判定「哪些型号接受高推理参数 reasoning_effort」的正则：型号名匹配上才下发该参数，否则自动剔除。留空表示这家厂商一律按模型默认推理。正则写错后端返回 422 并附解析错误。",
  default_model: "该厂商的兜底型号：任务降级到本厂商、而原型号不在它的清单里时改用这一个。留空时降级链会跳过本厂商，并在尝试记录里写明 no model mapping exists。建议从上面的型号清单里挑一个，否则填了也进不了模型目录。",
  fallback_providers: "失败降级的顺序清单：前一家失败就按顺序试下一家，位置即优先级，可用上移／下移调整。候选项是已存在的厂商标识。包含自身返回 422，引用不存在的标识同样返回 422；被引用的厂商停用时那一次尝试记为 skipped。仍被别行当作备选的厂商删不掉，后端返回 409 并点名是哪几行。",
  runtime_provider_ref: "运行时层（OpenCode）的供应商标识。它与本页的平台层厂商是两层不同的东西、互不引用：这里填的应是 OpenCode 侧配置文件里登记的 provider 名。留空则改用部署变量 OPENCODE_PROVIDER 的值。填错在本接口不会报错，但运行时首次拨号会失败。",
  enabled: "本行是否启用。停用是可逆操作，任务侧调用会立刻报 provider disabled；删除不可逆，且被 Agent 引用时后端会返回 409 并点名占用数。",
};

const TENANT_STATUS_LABELS = {
  active: "启用中（该租户的 API Key 可以正常调用租户接口）",
  suspended:
    "已停用（该租户密钥调租户接口返回 401，后台密钥代打该租户返回 404；停用可逆，重新启用即恢复）",
};

const TENANT_FIELD_HINTS = {
  name: "租户显示名，1～200 个字符，只做展示、不参与任何匹配；留空或超长后端返回 422。",
  api_key:
    "租户 API Key 由管理员在这里自己填（16～128 个字符），不是后端生成。库里只存它的 SHA-256 哈希，创建成功后这一段明文是最后一次显示，关掉表单或刷新页面都再也取不出来；与其他租户的 Key 重复时后端返回 409。",
  concurrency_limit:
    "该租户同时可提交的任务数上限：库里状态为排队中或运行中的任务数达到这个值时，新的任务提交被拒并返回 429（Tenant concurrency limit exceeded）。取值 1～10000，新建默认 100。",
  api_key_mask: "后端只回 SHA-256 哈希的前 8 位，用来比对「这个租户的 Key 是不是我以为的那把」，无法还原成明文。",
};

const TENANT_DEPENDENT_LABELS = {
  agents: "Agent 数",
  tasks: "任务数",
  files: "文件资产数",
  memory_entries: "长期记忆条数",
  memory_sessions: "记忆会话数",
};

function tenantDependencyCounts(detail) {
  const counts = {};
  for (const match of String(detail || "").matchAll(/([a-z_]+)=(\d+)/g)) {
    counts[match[1]] = Number(match[2]);
  }
  return counts;
}

function emptyTenantForm() {
  return { mode: "create", tenantId: "", name: "", api_key: "", concurrency_limit: 100 };
}

function tenantFormFromRow(row) {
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

function emptyProviderForm() {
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

function providerFormFromRow(row) {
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

function ListEditor({ label, items, onChange, placeholder, addLabel }) {
  const list = Array.isArray(items) ? items : [];
  function setItem(index, value) {
    const next = [...list];
    next[index] = value;
    onChange(next);
  }
  function moveItem(index, delta) {
    const target = index + delta;
    if (target < 0 || target >= list.length) return;
    const next = [...list];
    const [row] = next.splice(index, 1);
    next.splice(target, 0, row);
    onChange(next);
  }
  return (
    <div style={{ display: "grid", gap: 8 }}>
      {list.length === 0 && (
        <small style={{ color: "#64748b" }}>当前 0 项：下方按钮可新增；保持 0 项的含义见上面的说明。</small>
      )}
      {list.map((value, index) => (
        <div
          key={`${label}-${index}`}
          style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr) auto", gap: 8, alignItems: "center" }}
        >
          <input
            value={value}
            placeholder={placeholder}
            aria-label={`${label}第 ${index + 1} 项`}
            onChange={(event) => setItem(index, event.target.value)}
          />
          <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
            <button type="button" onClick={() => moveItem(index, -1)} disabled={index === 0}>上移</button>
            <button type="button" onClick={() => moveItem(index, 1)} disabled={index === list.length - 1}>下移</button>
            <button type="button" onClick={() => onChange(list.filter((_, i) => i !== index))}>删除本项</button>
          </div>
        </div>
      ))}
      <div>
        <button type="button" onClick={() => onChange([...list, ""])}>{addLabel}</button>
      </div>
    </div>
  );
}

async function adminErrorText(response, action) {
  let detail = "";
  try {
    const body = await response.json();
    if (typeof body?.detail === "string") detail = body.detail;
  } catch (error) {
    detail = "";
  }
  if (response.status === 401) return "管理员 Key 无效（HTTP 401）";
  if (response.status === 403) return detail || "该 Key 没有此租户的访问权限（HTTP 403）";
  return detail || `${action}失败（HTTP ${response.status}）`;
}

function App() {
  const [key, setKey] = useState("");
  const [overview, setOverview] = useState(null);
  const [error, setError] = useState("");
  const [agents, setAgents] = useState([]);
  const [selectedAgent, setSelectedAgent] = useState("");
  const [capacityAlerts, setCapacityAlerts] = useState([]);
  const [memory, setMemory] = useState([]);
  const [memoryText, setMemoryText] = useState("");
  const [memoryMessage, setMemoryMessage] = useState("");
  const [runtimeAgentId, setRuntimeAgentId] = useState("");
  const [workspacePath, setWorkspacePath] = useState("");
  const [opencodeUrl, setOpencodeUrl] = useState("");
  const [runtimeState, setRuntimeState] = useState(null);
  const [runtimeMessage, setRuntimeMessage] = useState("");
  const [tenantKey, setTenantKey] = useState("");
  const [providerAgents, setProviderAgents] = useState([]);
  const [providerAgentId, setProviderAgentId] = useState("");
  const [providerOptions, setProviderOptions] = useState([]);
  const [provider, setProvider] = useState("platform");
  const [savedProvider, setSavedProvider] = useState("platform");
  const [model, setModel] = useState("");
  const [modelTier, setModelTier] = useState("auto");
  const [modelToken, setModelToken] = useState("");
  const [modelTokenConfigured, setModelTokenConfigured] = useState(false);
  const [providerLoading, setProviderLoading] = useState(false);
  const [providerMessage, setProviderMessage] = useState("");
  const [modelProviders, setModelProviders] = useState([]);
  const [protocolOptions, setProtocolOptions] = useState([]);
  const [protocolDefault, setProtocolDefault] = useState("");
  const [modelProviderError, setModelProviderError] = useState("");
  const [modelProviderMessage, setModelProviderMessage] = useState("");
  const [modelProviderSaving, setModelProviderSaving] = useState(false);
  const [providerForm, setProviderForm] = useState(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState("");
  const [tenants, setTenants] = useState([]);
  const [tenantError, setTenantError] = useState("");
  const [tenantMessage, setTenantMessage] = useState("");
  const [tenantSaving, setTenantSaving] = useState(false);
  const [tenantForm, setTenantForm] = useState(null);
  const [confirmTenantId, setConfirmTenantId] = useState("");
  const [tenantAck, setTenantAck] = useState(false);
  const [tenantBlockers, setTenantBlockers] = useState(null);
  const [createdTenant, setCreatedTenant] = useState(null);

  function adminHeaders(apiKey) {
    const agent = agents.find((item) => item.id === selectedAgent);
    const headers = { Authorization: `Bearer ${apiKey}`, "Content-Type": "application/json" };
    if (agent?.tenant_id) headers["X-Tenant-Id"] = agent.tenant_id;
    return headers;
  }

  async function load() {
    setError("");
    const response = await fetch(`${api}/v1/admin/overview`, {
      headers: { Authorization: `Bearer ${key}` },
    });
    if (!response.ok) {
      setOverview(null);
      setError(await adminErrorText(response, "读取总览"));
      await loadModelProviderRegistry();
      return;
    }
    const data = await response.json();
    setOverview(data);
    const alerts = Array.isArray(data.capacity_alerts) ? data.capacity_alerts : [];
    setCapacityAlerts(alerts);
    await Promise.all([loadAdminAgents(key), loadModelProviderRegistry(), loadTenants()]);
  }

  async function loadAdminAgents(apiKey) {
    try {
      const response = await fetch(`${api}/v1/admin/agents`, {
        headers: { Authorization: `Bearer ${apiKey}` },
      });
      if (!response.ok) {
        setRuntimeMessage(await adminErrorText(response, "读取 Agent 列表"));
        return;
      }
      const data = await response.json();
      setAgents(data);
      if (data.length && !data.some((agent) => agent.id === selectedAgent)) {
        setSelectedAgent(data[0].id);
      }
      if (data.length && !data.some((agent) => agent.id === runtimeAgentId)) {
        setRuntimeAgentId(data[0].id);
      }
    } catch (requestError) {
      setRuntimeMessage(requestError.message || "读取 Agent 列表失败");
    }
  }

  async function loadProviderAgentList(event) {
    event.preventDefault();
    setProviderMessage("");
    try {
      const [agentsResponse, optionsResponse] = await Promise.all([
        fetch(`${api}/v1/agents`, {
          headers: { Authorization: `Bearer ${tenantKey}` },
        }),
        fetch(`${api}/v1/agents/model-providers`),
      ]);
      const agentsData = await agentsResponse.json();
      if (!agentsResponse.ok) {
        setProviderAgents([]);
        setProviderAgentId("");
        setProviderMessage(agentsData.detail || "租户 API Key 无效，无法读取 Agent");
        return;
      }
      const optionsData = await optionsResponse.json();
      if (!optionsResponse.ok) {
        setProviderMessage(optionsData.detail || "无法读取服务商和模型列表");
        return;
      }
      setProviderAgents(agentsData);
      setProviderOptions(optionsData.providers || []);
      const nextAgentId = agentsData[0]?.id || "";
      setProviderAgentId(nextAgentId);
      if (nextAgentId) await loadModelProvider(nextAgentId, tenantKey);
      else setProviderMessage("该租户还没有 Agent");
    } catch (requestError) {
      setProviderMessage(requestError.message || "读取 Agent 配置失败");
    }
  }

  async function loadModelProvider(agentId, apiKey = tenantKey) {
    if (!agentId || !apiKey) return;
    setProviderMessage("");
    setModelToken("");
    setProviderLoading(true);
    try {
      const response = await fetch(`${api}/v1/agents/${agentId}/model-provider`, {
        headers: { Authorization: `Bearer ${apiKey}` },
      });
      const data = await response.json();
      if (!response.ok) {
        setProviderMessage(data.detail || "读取模型配置失败");
        return;
      }
      setProvider(data.provider);
      setSavedProvider(data.provider);
      setModel(data.model);
      setModelTier(data.model_tier || "auto");
      setModelTokenConfigured(data.api_token_configured);
    } catch (requestError) {
      setProviderMessage(requestError.message || "读取模型配置失败");
    } finally {
      setProviderLoading(false);
    }
  }

  async function saveModelProvider(event) {
    event.preventDefault();
    if (!providerAgentId) return;
    setProviderMessage("");
    const body = { provider, model: model.trim(), model_tier: modelTier };
    if (provider !== "platform" && modelToken) body.api_token = modelToken;
    try {
      const response = await fetch(
        `${api}/v1/agents/${providerAgentId}/model-provider`,
        {
          method: "PUT",
          headers: {
            Authorization: `Bearer ${tenantKey}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify(body),
        },
      );
      const data = await response.json();
      if (!response.ok) {
        setProviderMessage(data.detail || "保存模型配置失败");
        return;
      }
      setSavedProvider(data.provider);
      setModel(data.model);
      setModelTier(data.model_tier || "auto");
      setModelTokenConfigured(data.api_token_configured);
      setModelToken("");
      setProviderMessage("模型服务配置已保存");
    } catch (requestError) {
      setProviderMessage(requestError.message || "保存模型配置失败");
    }
  }

  async function loadRuntimeStatus(agentId) {
    if (!agentId) return;
    setRuntimeMessage("");
    try {
      const response = await fetch(`${api}/v1/admin/agents/${agentId}/coding-runtime`, {
        headers: { Authorization: `Bearer ${key}` },
      });
      const data = await response.json();
      if (!response.ok) {
        setRuntimeState(null);
        setRuntimeMessage(data.detail || "无法读取运行时状态");
        return;
      }
      setRuntimeState(data);
      setWorkspacePath(data.workspace_path || "");
      setOpencodeUrl(data.opencode_url || "");
    } catch (requestError) {
      setRuntimeState(null);
      setRuntimeMessage(requestError.message || "读取运行时状态失败");
    }
  }

  async function saveRuntime(event) {
    event.preventDefault();
    if (!runtimeAgentId) return;
    setRuntimeMessage("");
    try {
      const response = await fetch(`${api}/v1/admin/agents/${runtimeAgentId}/coding-runtime`, {
        method: "PATCH",
        headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
        body: JSON.stringify({ workspace_path: workspacePath, opencode_url: opencodeUrl }),
      });
      const data = await response.json();
      if (!response.ok) {
        setRuntimeMessage(data.detail || "保存运行时配置失败");
        return;
      }
      await loadRuntimeStatus(runtimeAgentId);
      await loadAdminAgents(key);
      setRuntimeMessage("运行时配置已保存");
    } catch (requestError) {
      setRuntimeMessage(requestError.message || "保存运行时配置失败");
    }
  }

  async function removeRuntime() {
    if (!runtimeAgentId) return;
    setRuntimeMessage("");
    try {
      const response = await fetch(`${api}/v1/admin/agents/${runtimeAgentId}/coding-runtime`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${key}` },
      });
      if (!response.ok) {
        const data = await response.json();
        setRuntimeMessage(data.detail || "移除运行时失败");
        return;
      }
      await loadRuntimeStatus(runtimeAgentId);
      await loadAdminAgents(key);
      setRuntimeMessage("运行时已解绑");
    } catch (requestError) {
      setRuntimeMessage(requestError.message || "移除运行时失败");
    }
  }

  async function loadModelProviders() {
    try {
      const response = await fetch(`${api}/v1/admin/model-providers`, {
        headers: { Authorization: `Bearer ${key}` },
      });
      if (!response.ok) {
        setModelProviders([]);
        setModelProviderError(await adminErrorText(response, "读取模型厂商列表"));
        return;
      }
      setModelProviders(await response.json());
      setModelProviderError("");
    } catch (requestError) {
      setModelProviders([]);
      setModelProviderError(requestError.message || "读取模型厂商列表失败");
    }
  }

  async function loadProviderProtocols() {
    try {
      const response = await fetch(`${api}/v1/admin/model-providers/protocols`, {
        headers: { Authorization: `Bearer ${key}` },
      });
      if (!response.ok) {
        setProtocolOptions([]);
        setModelProviderError(await adminErrorText(response, "读取协议目录"));
        return;
      }
      const data = await response.json();
      setProtocolOptions(Array.isArray(data.protocols) ? data.protocols : []);
      setProtocolDefault(data.default || "");
    } catch (requestError) {
      setProtocolOptions([]);
      setModelProviderError(requestError.message || "读取协议目录失败");
    }
  }

  async function loadModelProviderRegistry() {
    await Promise.all([loadModelProviders(), loadProviderProtocols()]);
  }

  async function loadTenants() {
    try {
      const response = await fetch(`${api}/v1/admin/tenants`, {
        headers: { Authorization: `Bearer ${key}` },
      });
      if (!response.ok) {
        setTenants([]);
        setTenantError(await adminErrorText(response, "读取租户列表"));
        return;
      }
      const data = await response.json();
      setTenants(Array.isArray(data) ? data : []);
      setTenantError("");
    } catch (requestError) {
      setTenants([]);
      setTenantError(requestError.message || "读取租户列表失败");
    }
  }

  async function refreshOverview() {
    try {
      const response = await fetch(`${api}/v1/admin/overview`, {
        headers: { Authorization: `Bearer ${key}` },
      });
      if (!response.ok) return;
      const data = await response.json();
      setOverview(data);
      setCapacityAlerts(Array.isArray(data.capacity_alerts) ? data.capacity_alerts : []);
    } catch (requestError) {
      setTenantMessage(requestError.message || "总览读数未刷新，下方计数可能是上一轮的");
    }
  }

  function resetTenantConfirm() {
    setConfirmTenantId("");
    setTenantAck(false);
    setTenantBlockers(null);
  }

  function openTenantCreateForm() {
    setTenantMessage("");
    setCreatedTenant(null);
    resetTenantConfirm();
    setTenantForm(emptyTenantForm());
  }

  function openTenantEditForm(row) {
    setTenantMessage("");
    setCreatedTenant(null);
    resetTenantConfirm();
    setTenantForm(tenantFormFromRow(row));
  }

  function closeTenantForm() {
    setTenantForm(null);
    setCreatedTenant(null);
  }

  function setTenantField(field, value) {
    setTenantForm((form) => ({ ...form, [field]: value }));
  }

  async function submitTenantForm(event) {
    event.preventDefault();
    if (!tenantForm) return;
    setTenantMessage("");
    const creating = tenantForm.mode === "create";
    const name = tenantForm.name.trim();
    const limit = Number(tenantForm.concurrency_limit);
    if (!name || name.length > 200) {
      setTenantMessage("租户名称去掉首尾空格后需为 1～200 个字符。此请求未发送，后端不会被改动。");
      return;
    }
    if (!Number.isInteger(limit) || limit < 1 || limit > 10000) {
      setTenantMessage("并发上限需为 1～10000 的整数。此请求未发送，后端不会被改动。");
      return;
    }
    const payload = {};
    if (creating) {
      if (tenantForm.api_key.length < 16 || tenantForm.api_key.length > 128) {
        setTenantMessage(
          "租户 API Key 需为 16～128 个字符（按字符数计，含首尾空格）。此请求未发送，后端不会被改动。",
        );
        return;
      }
      payload.name = name;
      payload.api_key = tenantForm.api_key;
      payload.concurrency_limit = limit;
    } else {
      const row = tenants.find((item) => item.id === tenantForm.tenantId);
      if (name !== (row?.name || "")) payload.name = name;
      if (limit !== row?.concurrency_limit) payload.concurrency_limit = limit;
      if (!Object.keys(payload).length) {
        setTenantMessage(
          "名称与并发上限都和当前值相同，此请求未发送（后端对空改动返回 422）。要停用或启用请用列表里的「停用／启用」按钮。",
        );
        return;
      }
    }
    setTenantSaving(true);
    try {
      const response = await fetch(
        creating
          ? `${api}/v1/admin/tenants`
          : `${api}/v1/admin/tenants/${encodeURIComponent(tenantForm.tenantId)}`,
        {
          method: creating ? "POST" : "PATCH",
          headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        },
      );
      if (response.status === 409 && creating) {
        setTenantMessage(
          "这把 API Key 与已有租户重复（后端返回 409，API key already exists）。请换一把再提交；本请求未新建任何租户，列表未改动。",
        );
        return;
      }
      if (!response.ok) {
        setTenantMessage(await adminErrorText(response, creating ? "新建租户" : "保存租户"));
        return;
      }
      const saved = await response.json();
      await Promise.all([loadTenants(), refreshOverview()]);
      if (creating) {
        setCreatedTenant({ id: saved.id, name: saved.name, apiKey: saved.api_key });
        setTenantForm(null);
        setTenantMessage(
          `租户「${saved.name}」（标识 ${saved.id}）已新建，并发上限 ${saved.concurrency_limit}。这把密钥只在下框里显示这一次，关闭表单或刷新页面后接口只会再返回哈希前缀。`,
        );
      } else {
        setTenantForm(tenantFormFromRow(saved));
        setTenantMessage(
          `租户「${saved.name}」已保存：当前并发上限 ${saved.concurrency_limit}；密钥列显示的仍是哈希前缀，不是明文。`,
        );
      }
    } catch (requestError) {
      setTenantMessage(requestError.message || "保存租户失败");
    } finally {
      setTenantSaving(false);
    }
  }

  async function toggleTenantStatus(row) {
    setTenantMessage("");
    resetTenantConfirm();
    const suspending = row.status === "active";
    try {
      const response = await fetch(`${api}/v1/admin/tenants/${encodeURIComponent(row.id)}`, {
        method: "PATCH",
        headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
        body: JSON.stringify({ status: suspending ? "suspended" : "active" }),
      });
      if (!response.ok) {
        setTenantMessage(await adminErrorText(response, suspending ? "停用租户" : "启用租户"));
        return;
      }
      const saved = await response.json();
      await loadTenants();
      setTenantMessage(
        suspending
          ? `租户「${saved.name}」已停用：该密钥再调租户接口会返回 401，后台密钥代打该租户返回 404；停用可逆，点「启用」即恢复。`
          : `租户「${saved.name}」已启用：该密钥恢复调用租户接口。`,
      );
    } catch (requestError) {
      setTenantMessage(requestError.message || (suspending ? "停用租户失败" : "启用租户失败"));
    }
  }

  async function deleteTenant(row) {
    setTenantMessage("");
    if (confirmTenantId !== row.id) {
      setConfirmTenantId(row.id);
      setTenantBlockers(null);
      setTenantAck(false);
      return;
    }
    if (!tenantAck) {
      setTenantMessage("请先勾选下方的确认项，再点「确认删除」；此请求未发送。");
      return;
    }
    setTenantSaving(true);
    try {
      const response = await fetch(`${api}/v1/admin/tenants/${encodeURIComponent(row.id)}`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${key}` },
      });
      if (response.status === 409) {
        const data = await response.json().catch(() => ({}));
        setTenantBlockers({
          id: row.id,
          name: row.name,
          counts: tenantDependencyCounts(data.detail),
          detail: data.detail || "",
        });
        setTenantMessage(
          `租户「${row.name}」未被删除：后端返回 409，下面逐项列出它仍持有的记录数。请先清理这些记录，或改用「停用」。`,
        );
        return;
      }
      if (!response.ok) {
        setTenantMessage(await adminErrorText(response, "删除租户"));
        return;
      }
      resetTenantConfirm();
      if (tenantForm?.mode === "edit" && tenantForm.tenantId === row.id) closeTenantForm();
      await Promise.all([loadTenants(), loadAdminAgents(key), refreshOverview()]);
      setTenantMessage(
        `租户「${row.name}」（标识 ${row.id}）已删除：删除时该租户名下没有任何记录，此操作不可逆，列表与总览已刷新。`,
      );
    } catch (requestError) {
      setTenantMessage(requestError.message || "删除租户失败");
    } finally {
      setTenantSaving(false);
    }
  }

  function openProviderCreateForm() {
    setModelProviderMessage("");
    setConfirmDeleteId("");
    setProviderForm({ ...emptyProviderForm(), protocol: protocolDefault });
  }

  function openProviderEditForm(row) {
    setModelProviderMessage("");
    setConfirmDeleteId("");
    setProviderForm(providerFormFromRow(row));
  }

  function setProviderField(field, value) {
    setProviderForm((form) => ({ ...form, [field]: value }));
  }

  async function submitProviderForm(event) {
    event.preventDefault();
    if (!providerForm) return;
    setModelProviderMessage("");
    const creating = providerForm.mode === "create";
    const providerId = providerForm.providerId.trim();
    const baseUrl = providerForm.base_url.trim();
    const draftProtocol = providerForm.protocol || protocolDefault;
    if (creating && !/^[a-z0-9][a-z0-9_-]{0,59}$/.test(providerId)) {
      setModelProviderMessage(
        "厂商标识格式不合规则：需以小写字母或数字开头，后接小写字母、数字、下划线或短横线，总长 1～60 字符。此请求未发送，后端不会被改动。",
      );
      return;
    }
    if ((creating || baseUrl) && !/^https?:\/\/[^/]+/i.test(baseUrl)) {
      setModelProviderMessage(
        creating
          ? "API 地址必须以 http:// 或 https:// 开头并带主机名，否则后端返回 422。请改正后再提交；仅平台默认行可以留空。"
          : "API 地址必须以 http:// 或 https:// 开头并带主机名，否则后端返回 422。留空表示保留该厂商现有地址，不会改动。",
      );
      return;
    }
    const payload = {
      name: providerForm.name.trim(),
      protocol: draftProtocol,
      models: providerForm.models.map((item) => item.trim()).filter(Boolean),
      capabilities: providerForm.capabilities.map((item) => item.trim()).filter(Boolean),
      reasoning_model_pattern: providerForm.reasoning_model_pattern.trim() || null,
      default_model: providerForm.default_model.trim(),
      fallback_providers: providerForm.fallback_providers.map((item) => item.trim()).filter(Boolean),
      runtime_provider_ref: providerForm.runtime_provider_ref.trim(),
      enabled: providerForm.enabled,
    };
    if (creating || baseUrl) payload.base_url = baseUrl;
    if (providerForm.api_token) payload.api_token = providerForm.api_token;
    if (providerForm.clear_api_token) payload.clear_api_token = true;
    if (creating) payload.id = providerId;
    setModelProviderSaving(true);
    try {
      const response = await fetch(
        creating
          ? `${api}/v1/admin/model-providers`
          : `${api}/v1/admin/model-providers/${encodeURIComponent(providerId)}`,
        {
          method: creating ? "POST" : "PATCH",
          headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        },
      );
      if (!response.ok) {
        setModelProviderMessage(await adminErrorText(response, creating ? "新建模型厂商" : "保存模型厂商"));
        return;
      }
      const saved = await response.json();
      await loadModelProviders();
      if (creating) setProviderForm(null);
      else setProviderForm(providerFormFromRow(saved));
      setModelProviderMessage(
        creating
          ? `模型厂商「${saved.name}」（标识 ${saved.id}）已新建，共 ${saved.models.length} 个型号已登记`
          : `模型厂商「${saved.name}」已保存：型号 ${saved.models.length} 个、备选 ${saved.fallback_providers.length} 个、密钥${saved.api_token_configured ? "已配置" : "未配置"}`,
      );
    } catch (requestError) {
      setModelProviderMessage(requestError.message || "保存模型厂商失败");
    } finally {
      setModelProviderSaving(false);
    }
  }

  async function toggleProviderEnabled(row) {
    setModelProviderMessage("");
    const actionText = row.enabled ? "停用模型厂商" : "启用模型厂商";
    try {
      const response = await fetch(`${api}/v1/admin/model-providers/${encodeURIComponent(row.id)}`, {
        method: "PATCH",
        headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: !row.enabled }),
      });
      if (!response.ok) {
        setModelProviderMessage(await adminErrorText(response, actionText));
        return;
      }
      await loadModelProviders();
      setModelProviderMessage(
        `模型厂商「${row.name}」已${row.enabled ? "停用" : "启用"}；停用可逆，选中它的 Agent 在停用期间调用会报 provider disabled`,
      );
    } catch (requestError) {
      setModelProviderMessage(requestError.message || `${actionText}失败`);
    }
  }

  async function deleteProvider(row) {
    if (confirmDeleteId !== row.id) {
      setConfirmDeleteId(row.id);
      setModelProviderMessage(
        `即将删除模型厂商「${row.name}」（标识 ${row.id}）。这是不可逆操作：被 Agent 引用或被其他行当作备选时后端会返回 409 并点名占用数。请再点一次「确认删除」。`,
      );
      return;
    }
    setConfirmDeleteId("");
    setModelProviderMessage("");
    try {
      const response = await fetch(`${api}/v1/admin/model-providers/${encodeURIComponent(row.id)}`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${key}` },
      });
      if (!response.ok) {
        setModelProviderMessage(await adminErrorText(response, "删除模型厂商"));
        return;
      }
      if (providerForm?.mode === "edit" && providerForm.providerId === row.id) setProviderForm(null);
      await loadModelProviders();
      setModelProviderMessage(`模型厂商「${row.name}」（标识 ${row.id}）已删除，列表已刷新`);
    } catch (requestError) {
      setModelProviderMessage(requestError.message || "删除模型厂商失败");
    }
  }

  function providerField(field, label, value, options = {}) {
    const { type = "text", hintKey = field, ...extra } = options;
    return (
      <label style={{ display: "grid", gap: 6, marginBottom: 12 }}>
        {label}
        <input
          type={type}
          value={value}
          onChange={(event) => setProviderField(field, event.target.value)}
          autoComplete="off"
          {...extra}
        />
        <small style={{ color: "#64748b" }}>{PROVIDER_FIELD_HINTS[hintKey]}</small>
      </label>
    );
  }

  async function loadMemory() {
    if (!selectedAgent) return;
    setMemoryMessage("");
    const response = await fetch(
      `${api}/v1/memory?agent_id=${encodeURIComponent(selectedAgent)}`,
      { headers: adminHeaders(key) },
    );
    if (!response.ok) {
      setMemory([]);
      const data = await response.json().catch(() => ({}));
      setMemoryMessage(data.detail || `读取记忆失败（HTTP ${response.status}）`);
      return;
    }
    setMemory((await response.json()).data);
  }

  async function addMemory() {
    if (!selectedAgent || !memoryText.trim()) return;
    setMemoryMessage("");
    const response = await fetch(`${api}/v1/memory`, {
      method: "POST",
      headers: adminHeaders(key),
      body: JSON.stringify({ agent_id: selectedAgent, content: memoryText, scope: "long_term" }),
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      setMemoryMessage(data.detail || `添加记忆失败（HTTP ${response.status}）`);
      return;
    }
    setMemoryText("");
    await loadMemory();
  }

  async function deleteMemory(memoryId) {
    setMemoryMessage("");
    const response = await fetch(`${api}/v1/memory/${encodeURIComponent(memoryId)}`, {
      method: "DELETE",
      headers: adminHeaders(key),
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      setMemoryMessage(data.detail || `删除记忆失败（HTTP ${response.status}）`);
      return;
    }
    await loadMemory();
  }

  useEffect(() => {
    if (selectedAgent) loadMemory();
  }, [selectedAgent]);

  useEffect(() => {
    if (runtimeAgentId && key) loadRuntimeStatus(runtimeAgentId);
  }, [runtimeAgentId, key]);

  useEffect(() => {
    if (key) load();
  }, []);

  return (
    <main style={{ maxWidth: 960, margin: "40px auto", fontFamily: "system-ui", padding: "0 20px" }}>
      <h1>Hermes 运营后台</h1>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 24 }}>
        <input
          type="password"
          value={key}
          onChange={(event) => setKey(event.target.value)}
          placeholder="管理员 API Key"
          style={{ flex: 1, padding: 10 }}
        />
        <button onClick={load} style={{ padding: "10px 18px" }}>查询</button>
      </div>
      {error && <p style={{ color: "#b91c1c" }}>{error}</p>}
      {overview && (
        <section style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(180px,1fr))", gap: 16 }}>
          {Object.entries(overview)
            .filter(([, value]) => typeof value === "number" || typeof value === "string")
            .map(([label, value]) => (
              <article key={label} style={{ border: "1px solid #ddd", borderRadius: 10, padding: 20 }}>
                <div style={{ color: "#64748b" }}>{OVERVIEW_LABELS[label] || label}</div>
                <strong style={{ fontSize: 28 }}>{value}</strong>
                {OVERVIEW_HINTS[label] && (
                  <div style={{ color: "#94a3b8", fontSize: 12, marginTop: 6 }}>{OVERVIEW_HINTS[label]}</div>
                )}
              </article>
            ))}
        </section>
      )}
      {overview && (
        <p style={{ color: capacityAlerts.length ? "#b91c1c" : "#64748b" }}>
          OpenCode 运行时容量告警：当前 {capacityAlerts.length} 个。
          {capacityAlerts.length === 0
            ? " 0 表示已绑定 OpenCode 的 Agent 中，没有任何一个活跃任务数达到并发上限的 80%。"
            : ` ${capacityAlerts
                .map(
                  (alert) =>
                    `${alert.agent_name}：活跃 ${alert.active_tasks}／上限 ${alert.limit}（${alert.severity === "critical" ? "已达上限" : "接近上限"}）`,
                )
                .join("；")}`}
        </p>
      )}
      <section style={{ marginTop: 32, border: "1px solid #ddd", borderRadius: 10, padding: 20 }}>
        <h2>租户管理</h2>
        <p style={{ color: "#64748b" }}>
          租户是数据隔离与并发上限的根对象：Agent、任务、文件资产和记忆都挂在租户下面，这一节只认页面顶部填写的管理员
          API Key，不需要任何租户自己的密钥。新建时这把租户密钥由管理员自己填，创建成功后明文只在该页面显示一次，之后所有接口只返回它的哈希前缀，后端也不提供改密钥的入口。
        </p>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 12 }}>
          <button type="button" onClick={loadTenants} disabled={tenantSaving}>刷新租户列表</button>
          <button type="button" onClick={openTenantCreateForm} disabled={tenantSaving}>新建租户</button>
        </div>
        <p style={{ color: tenantError ? "#b91c1c" : "#64748b" }}>
          租户清单：当前读到 {tenants.length} 个。
          {tenants.length === 0 &&
            " 0 表示没有从 /v1/admin/tenants 读到任何行（管理员 Key 无效、请求失败或库里确实还没有租户都会显示成 0，看下方的红色提示区分前两种）。"}
          {tenants.length > 0 &&
            ` 其中启用中 ${tenants.filter((row) => row.status === "active").length} 个、已停用 ${
              tenants.filter((row) => row.status !== "active").length
            } 个。后端按创建时间倒序返回，但列表接口不回创建时间字段，所以这里不显示时间。`}
        </p>
        {tenantError && <p style={{ color: "#b91c1c" }}>租户列表读取错误：{tenantError}</p>}
        {tenantMessage && <p role="status">{tenantMessage}</p>}
        {createdTenant && (
          <article style={{ border: "1px solid #15803d", borderRadius: 10, padding: 16, marginBottom: 16 }}>
            <strong>新租户的密钥（只在这里显示一次）</strong>
            <p style={{ margin: "8px 0" }}>
              租户「{createdTenant.name}」（标识 {createdTenant.id}）
            </p>
            <code
              style={{
                display: "block",
                padding: 10,
                background: "#f1f5f9",
                borderRadius: 6,
                wordBreak: "break-all",
                userSelect: "all",
              }}
            >
              {createdTenant.apiKey}
            </code>
            <p style={{ color: "#b91c1c", fontSize: 13, margin: "8px 0 0" }}>
              现在就把它交给对应租户。本页不保存它，关闭表单或刷新页面后接口只会再返回哈希前缀；密钥本身无法改动或重置（编辑接口只接受名称、状态、并发上限三样），丢了只能另建租户。
            </p>
          </article>
        )}
        {tenantBlockers && (
          <article style={{ border: "1px solid #b91c1c", borderRadius: 10, padding: 16, marginBottom: 16 }}>
            <strong style={{ color: "#b91c1c" }}>
              删除被拒：租户「{tenantBlockers.name}」仍持有记录（后端返回 HTTP 409，未删除任何东西）
            </strong>
            {Object.keys(tenantBlockers.counts).length > 0 ? (
              <ul style={{ margin: "8px 0" }}>
                {Object.entries(tenantBlockers.counts).map(([field, count]) => (
                  <li key={field}>
                    {TENANT_DEPENDENT_LABELS[field] || field}：{count}
                  </li>
                ))}
              </ul>
            ) : (
              <p style={{ margin: "8px 0" }}>这次没能从后端正文里解析出「类别=数字」形式的计数，原话见下面一行。</p>
            )}
            {tenantBlockers.detail && (
              <p style={{ color: "#94a3b8", fontSize: 12, wordBreak: "break-all", margin: 0 }}>
                后端原文：{tenantBlockers.detail}
              </p>
            )}
          </article>
        )}
        {tenants.length > 0 && (
          <div style={{ display: "grid", gap: 16 }}>
            {tenants.map((row) => (
              <article key={row.id} style={{ border: "1px solid #e5e7eb", borderRadius: 10, padding: 16 }}>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "baseline", marginBottom: 8 }}>
                  <strong style={{ wordBreak: "break-all" }}>{row.name}</strong>
                  <span style={{ color: "#64748b", wordBreak: "break-all" }}>标识 {row.id}</span>
                  <span style={{ color: row.status === "active" ? "#15803d" : "#b91c1c" }}>
                    {row.status === "active" ? "启用中" : "已停用"}
                  </span>
                </div>
                <dl
                  style={{
                    display: "grid",
                    gridTemplateColumns: "minmax(96px, 45%) minmax(0, 1fr)",
                    gap: "4px 16px",
                    fontSize: 14,
                    margin: 0,
                  }}
                >
                  <dt style={{ color: "#64748b" }}>状态含义</dt>
                  <dd style={{ margin: 0 }}>{TENANT_STATUS_LABELS[row.status] || `未识别的状态值 ${row.status}`}</dd>
                  <dt style={{ color: "#64748b" }}>并发任务上限</dt>
                  <dd style={{ margin: 0 }}>
                    {row.concurrency_limit}：该租户处于排队中或运行中的任务数达到这个值时，新的任务提交返回 429。
                  </dd>
                  <dt style={{ color: "#64748b" }}>密钥前缀</dt>
                  <dd style={{ margin: 0, wordBreak: "break-all" }}>
                    {row.api_key || "接口未回该字段"} — {TENANT_FIELD_HINTS.api_key_mask}
                  </dd>
                </dl>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 12 }}>
                  <button type="button" onClick={() => openTenantEditForm(row)} disabled={tenantSaving}>
                    编辑
                  </button>
                  <button type="button" onClick={() => toggleTenantStatus(row)} disabled={tenantSaving}>
                    {row.status === "active" ? "停用" : "启用"}
                  </button>
                  {confirmTenantId === row.id ? (
                    <button type="button" onClick={resetTenantConfirm} disabled={tenantSaving}>
                      取消删除
                    </button>
                  ) : (
                    <button type="button" onClick={() => deleteTenant(row)} disabled={tenantSaving}>
                      删除
                    </button>
                  )}
                </div>
                {confirmTenantId === row.id && (
                  <div style={{ border: "1px solid #b91c1c", borderRadius: 10, padding: 12, marginTop: 12 }}>
                    <strong style={{ color: "#b91c1c" }}>
                      二次确认：删除租户「{row.name}」（标识 {row.id}）
                    </strong>
                    <p style={{ fontSize: 13, margin: "8px 0" }}>
                      删除不可逆，密钥也无法改动或重置。后端会先检查该租户名下的 Agent、任务、文件资产、长期记忆与记忆会话：只要有一类不为
                      0，就返回 409 并逐项报数、一条记录都不删；只有五类全为 0 才会真的删除这个租户。这份计数只能这样取，列表接口不回这些字段。
                    </p>
                    <label style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
                      <input
                        type="checkbox"
                        checked={tenantAck}
                        onChange={(event) => setTenantAck(event.target.checked)}
                      />
                      我已确认不再需要租户「{row.name}」，并知道删除后无法恢复
                    </label>
                    <div style={{ marginTop: 8 }}>
                      <button type="button" onClick={() => deleteTenant(row)} disabled={tenantSaving}>
                        {tenantBlockers?.id === row.id ? "再次尝试删除（上一次 409 显示仍有依赖）" : "确认删除"}
                      </button>
                    </div>
                  </div>
                )}
              </article>
            ))}
          </div>
        )}
        {tenantForm && (
          <form
            onSubmit={submitTenantForm}
            style={{ marginTop: 16, borderTop: "1px solid #e5e7eb", paddingTop: 16 }}
          >
            <h3>{tenantForm.mode === "create" ? "新建租户" : `编辑租户 ${tenantForm.tenantId}`}</h3>
            <label style={{ display: "grid", gap: 6, marginBottom: 12 }}>
              租户名称
              <input
                value={tenantForm.name}
                onChange={(event) => setTenantField("name", event.target.value)}
                placeholder="例如 内部研发租户"
                maxLength={200}
                autoComplete="off"
                required
              />
              <small style={{ color: "#64748b" }}>{TENANT_FIELD_HINTS.name}</small>
            </label>
            {tenantForm.mode === "create" ? (
              <label style={{ display: "grid", gap: 6, marginBottom: 12 }}>
                租户 API Key（由你自填，创建后无法再查看或改动）
                <input
                  type="text"
                  value={tenantForm.api_key}
                  onChange={(event) => setTenantField("api_key", event.target.value)}
                  placeholder="给这个租户起一把 16～128 字符的密钥"
                  autoComplete="new-password"
                  minLength={16}
                  maxLength={128}
                  required
                />
                <small
                  style={{
                    color:
                      tenantForm.api_key.length >= 16 && tenantForm.api_key.length <= 128 ? "#15803d" : "#b91c1c",
                  }}
                >
                  当前 {tenantForm.api_key.length} 个字符，合规区间 16～128（按字符数计，首尾空格也算）。
                </small>
                <small style={{ color: "#64748b" }}>{TENANT_FIELD_HINTS.api_key}</small>
              </label>
            ) : (
              <p style={{ color: "#64748b", fontSize: 13, marginBottom: 12 }}>
                密钥不参与编辑，当前显示 {tenantForm.keyMask || "（接口未回前缀）"}。{TENANT_FIELD_HINTS.api_key_mask}
              </p>
            )}
            <label style={{ display: "grid", gap: 6, marginBottom: 12 }}>
              并发任务上限
              <input
                type="number"
                value={tenantForm.concurrency_limit}
                onChange={(event) =>
                  setTenantField("concurrency_limit", event.target.value === "" ? "" : Number(event.target.value))
                }
                min={1}
                max={10000}
                step={1}
                required
              />
              <small style={{ color: "#64748b" }}>{TENANT_FIELD_HINTS.concurrency_limit}</small>
            </label>
            {tenantForm.mode === "edit" && (
              <p style={{ color: "#64748b", fontSize: 13, marginBottom: 12 }}>
                本表单只提交改动过的名称与并发上限；要停用或启用请用列表里的「停用／启用」按钮，那样改的是状态字段。
              </p>
            )}
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
              <button type="submit" disabled={tenantSaving}>
                {tenantSaving ? "提交中..." : tenantForm.mode === "create" ? "创建租户" : "保存修改"}
              </button>
              <button type="button" onClick={closeTenantForm} disabled={tenantSaving}>
                取消（关闭表单，不发送请求）
              </button>
            </div>
          </form>
        )}
      </section>
      <section style={{ marginTop: 32, border: "1px solid #ddd", borderRadius: 10, padding: 20 }}>
        <h2>Agent 模型与 API Token</h2>
        <p style={{ color: "#64748b" }}>
          平台默认模型由管理员配置。也可以为每个 Agent 单独选择服务商、模型并设置 Token。
          Token 仅在保存时发送，不会保存在浏览器或再次显示。
        </p>
        <form onSubmit={loadProviderAgentList} style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 16 }}>
          <input
            type="password"
            autoComplete="off"
            value={tenantKey}
            onChange={(event) => setTenantKey(event.target.value)}
            placeholder="租户 API Key"
            required
            style={{ flex: 1, padding: 10 }}
          />
          <button type="submit" style={{ padding: "10px 18px" }}>读取我的 Agent</button>
        </form>
        {providerAgents.length > 0 && (
          <form onSubmit={saveModelProvider}>
            <label style={{ display: "grid", gap: 6, marginBottom: 12 }}>
              Agent
              <select
                value={providerAgentId}
                onChange={async (event) => {
                  setModelTokenConfigured(false);
                  setModelToken("");
                  const agentId = event.target.value;
                  setProviderAgentId(agentId);
                  await loadModelProvider(agentId);
                }}
              >
                {providerAgents.map((agent) => (
                  <option key={agent.id} value={agent.id}>{agent.name}</option>
                ))}
              </select>
            </label>
            <label style={{ display: "grid", gap: 6, marginBottom: 12 }}>
              模型服务商
              <select
                value={provider}
                onChange={(event) => {
                  setProvider(event.target.value);
                  setModelToken("");
                }}
              >
                {providerOptions.map((option) => (
                  <option key={option.id} value={option.id}>{option.name}</option>
                ))}
              </select>
            </label>
            <label style={{ display: "grid", gap: 6, marginBottom: 12 }}>
              模型
              <input
                list={`models-${provider}`}
                value={model}
                onChange={(event) => setModel(event.target.value)}
                placeholder="例如 qwen-plus 或 deepseek-chat"
                required
              />
              <datalist id={`models-${provider}`}>
                {(providerOptions.find((option) => option.id === provider)?.models || []).map((name) => (
                  <option key={name} value={name} />
                ))}
              </datalist>
              <small style={{ color: "#64748b" }}>可选择建议项，也可以填写该服务商支持的其他模型 ID。</small>
            </label>
            <label style={{ display: "grid", gap: 6, marginBottom: 12 }}>
              推理档位
              <select value={modelTier} onChange={(event) => setModelTier(event.target.value)}>
                <option value="auto">自动（按任务复杂度）</option>
                <option value="standard">Standard（模型默认推理）</option>
                <option value="high">High（高推理）</option>
                <option value="max">Max（最大推理）</option>
              </select>
              <small style={{ color: "#64748b" }}>
                自动按当前模型选推理强度：分析/比较/规划或提示词达到 500 字用 High；架构/根因/跨模块或达到 1800 字用 Max；其余用 Standard。模型能力未确认时回退为模型默认推理。
              </small>
            </label>
            {provider !== "platform" && (
              <label style={{ display: "grid", gap: 6, marginBottom: 12 }}>
                API Token {modelTokenConfigured && savedProvider === provider ? "（已配置；留空则保留现有 Token）" : ""}
                <input
                  type="password"
                  autoComplete="new-password"
                  value={modelToken}
                  onChange={(event) => setModelToken(event.target.value)}
                  placeholder={modelTokenConfigured && savedProvider === provider ? "留空以保留当前 Token" : "输入此 Agent 专用 Token"}
                  required={!modelTokenConfigured || savedProvider !== provider}
                />
              </label>
            )}
            <button type="submit" disabled={!providerAgentId || providerLoading}>
              {providerLoading ? "读取中..." : "保存模型配置"}
            </button>
          </form>
        )}
        {providerMessage && <p role="status">{providerMessage}</p>}
      </section>
      <section style={{ marginTop: 32, border: "1px solid #ddd", borderRadius: 10, padding: 20 }}>
        <h2>模型厂商</h2>
        <p style={{ color: "#64748b" }}>
          这里管理的是平台层的模型服务商（Hermes Provider）：每一行对应数据表 model_providers 的一条记录，租户创建
          Agent 时能选到哪些服务商、能选到哪些型号、失败后按什么顺序降级，都由这些行决定。它与运行时层的 OpenCode
          Provider 是两层不同的东西、互不引用，本节的「运行时引用」只是把 OpenCode 侧的标识记在行上。
          密钥只在保存时发送并在后端加密落库，页面和接口都只会看到「是否已配置」，永远不会回显明文。
        </p>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 12 }}>
          <button type="button" onClick={loadModelProviderRegistry} disabled={modelProviderSaving}>刷新列表与协议</button>
          <button type="button" onClick={openProviderCreateForm} disabled={modelProviderSaving}>新建厂商</button>
        </div>
        <p style={{ color: modelProviderError ? "#b91c1c" : "#64748b" }}>
          模型厂商清单：当前 {modelProviders.length} 行。
          {modelProviders.length === 0 &&
            " 0 行表示还没有从 /v1/admin/model-providers 读到数据（未登录、请求失败或库里确实没有行都会计为 0，请看下方红色提示区分）。"}
          {modelProviders.length > 0 &&
            ` 其中已启用 ${modelProviders.filter((row) => row.enabled).length} 行、已停用 ${modelProviders.filter((row) => !row.enabled).length} 行、内置 ${modelProviders.filter((row) => row.builtin).length} 行（内置行只允许停用，不允许删除）。`}
        </p>
        {modelProviderError && <p style={{ color: "#b91c1c" }}>列表读取错误：{modelProviderError}</p>}
        {modelProviderMessage && <p role="status">{modelProviderMessage}</p>}
        {modelProviders.length > 0 && (
          <div style={{ display: "grid", gap: 16 }}>
            {modelProviders.map((row) => (
              <article key={row.id} style={{ border: "1px solid #e5e7eb", borderRadius: 10, padding: 16 }}>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "baseline", marginBottom: 8 }}>
                  <strong style={{ wordBreak: "break-all" }}>{row.name}</strong>
                  <span style={{ color: "#64748b", wordBreak: "break-all" }}>标识 {row.id}</span>
                  <span style={{ color: row.enabled ? "#15803d" : "#b91c1c" }}>
                    {row.enabled ? "已启用" : "已停用"}
                  </span>
                  {row.builtin && <span style={{ color: "#64748b" }}>内置行</span>}
                </div>
                <dl
                  style={{
                    display: "grid",
                    gridTemplateColumns: "minmax(96px, 45%) minmax(0, 1fr)",
                    gap: "4px 16px",
                    fontSize: 14,
                    margin: 0,
                  }}
                >
                  <dt style={{ color: "#64748b" }}>API 地址</dt>
                  <dd style={{ margin: 0, wordBreak: "break-all" }}>
                    {row.base_url || "未填写（平台默认行改用部署变量 OPENAI_API_BASE，不是读取失败）"}
                  </dd>
                  <dt style={{ color: "#64748b" }}>协议</dt>
                  <dd style={{ margin: 0 }}>{row.protocol}</dd>
                  <dt style={{ color: "#64748b" }}>能力声明</dt>
                  <dd style={{ margin: 0, wordBreak: "break-all" }}>
                    {row.capabilities.length
                      ? `共 ${row.capabilities.length} 项：${row.capabilities.join("、")}`
                      : "共 0 项：该行没有标注任何能力（后端不据此拦截请求）"}
                  </dd>
                  <dt style={{ color: "#64748b" }}>型号清单</dt>
                  <dd style={{ margin: 0, wordBreak: "break-all" }}>
                    {row.models.length
                      ? `共声明 ${row.models.length} 个型号：${row.models.join("、")}`
                      : "共声明 0 个型号：租户侧选择器列不出型号，自建行需在本节补填"}
                  </dd>
                  <dt style={{ color: "#64748b" }}>默认型号</dt>
                  <dd style={{ margin: 0, wordBreak: "break-all" }}>
                    {row.default_model || "未设置：降级到本厂商且原型号不在清单内时会跳过本厂商"}
                  </dd>
                  <dt style={{ color: "#64748b" }}>备选降级序</dt>
                  <dd style={{ margin: 0, wordBreak: "break-all" }}>
                    {row.fallback_providers.length
                      ? `按顺序共 ${row.fallback_providers.length} 家：${row.fallback_providers
                          .map((id, index) => `${index + 1}. ${id}`)
                          .join(" → ")}`
                      : "共 0 家备选：本厂商失败后不再降级，任务直接报错"}
                  </dd>
                  <dt style={{ color: "#64748b" }}>运行时引用</dt>
                  <dd style={{ margin: 0, wordBreak: "break-all" }}>
                    {row.runtime_provider_ref || "未填写：运行时层改用部署变量 OPENCODE_PROVIDER 的值"}
                  </dd>
                  <dt style={{ color: "#64748b" }}>推理型号正则</dt>
                  <dd style={{ margin: 0, wordBreak: "break-all" }}>
                    {row.reasoning_model_pattern || "未设置：本厂商一律按模型默认推理，不下发 reasoning_effort"}
                  </dd>
                  <dt style={{ color: "#64748b" }}>启用状态</dt>
                  <dd style={{ margin: 0 }}>{PROVIDER_ENABLED_STATES[String(row.enabled)]}</dd>
                  <dt style={{ color: "#64748b" }}>密钥</dt>
                  <dd style={{ margin: 0 }}>{PROVIDER_TOKEN_STATES[String(row.api_token_configured)]}</dd>
                </dl>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 12 }}>
                  <button type="button" onClick={() => openProviderEditForm(row)} disabled={modelProviderSaving}>
                    编辑
                  </button>
                  <button type="button" onClick={() => toggleProviderEnabled(row)} disabled={modelProviderSaving}>
                    {row.enabled ? "停用" : "启用"}
                  </button>
                  {row.builtin ? (
                    <button type="button" disabled title="内置厂商只可停用，不可删除">删除（内置行禁止）</button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => deleteProvider(row)}
                      disabled={modelProviderSaving}
                      style={{ color: confirmDeleteId === row.id ? "#b91c1c" : undefined }}
                    >
                      {confirmDeleteId === row.id ? "确认删除" : "删除"}
                    </button>
                  )}
                </div>
                {row.builtin && (
                  <p style={{ color: "#94a3b8", fontSize: 12, margin: "8px 0 0" }}>
                    内置行由代码定义并在首次列表读取时落库：DELETE 会返回 409 并要求改用停用，此处已禁用删除按钮。
                  </p>
                )}
              </article>
            ))}
          </div>
        )}
        {providerForm &&
          (() => {
            const form = providerForm;
            const creating = form.mode === "create";
            const fallbackCandidates = modelProviders.filter((row) => row.id !== form.providerId);
            function setFallbackItem(index, value) {
              const next = [...form.fallback_providers];
              next[index] = value;
              setProviderField("fallback_providers", next);
            }
            function moveFallback(index, delta) {
              const target = index + delta;
              if (target < 0 || target >= form.fallback_providers.length) return;
              const next = [...form.fallback_providers];
              const [row] = next.splice(index, 1);
              next.splice(target, 0, row);
              setProviderField("fallback_providers", next);
            }
            return (
              <form
                onSubmit={submitProviderForm}
                style={{ marginTop: 16, borderTop: "1px solid #e5e7eb", paddingTop: 16 }}
              >
                <h3>{creating ? "新建模型厂商" : `编辑模型厂商 ${form.providerId}`}</h3>
                {creating
                  ? providerField("providerId", "厂商标识（创建后不可改）", form.providerId, {
                      required: true,
                      hintKey: "id",
                      placeholder: "例如 my-vendor",
                    })
                  : null}
                {providerField("name", "显示名", form.name, { placeholder: form.providerId || "留空即按标识显示" })}
                {providerField("base_url", "API 地址", form.base_url, {
                  placeholder: "https://api.example.com/v1",
                })}
                <label style={{ display: "grid", gap: 6, marginBottom: 12 }}>
                  协议（候选项来自协议目录接口，共 {protocolOptions.length} 项）
                  <select
                    value={form.protocol || protocolDefault}
                    onChange={(event) => setProviderField("protocol", event.target.value)}
                  >
                    {protocolOptions.length === 0 && <option value={protocolDefault}>{protocolDefault || "未取到协议目录"}</option>}
                    {protocolOptions.map((item) => (
                      <option key={item} value={item}>
                        {item}
                        {item === protocolDefault ? "（协议目录默认值）" : ""}
                      </option>
                    ))}
                  </select>
                  <small style={{ color: "#64748b" }}>{PROVIDER_FIELD_HINTS.protocol}</small>
                </label>
                <div style={{ display: "grid", gap: 6, marginBottom: 12 }}>
                  <span>型号清单（有序，当前 {form.models.length} 项）</span>
                  <small style={{ color: "#64748b" }}>{PROVIDER_FIELD_HINTS.models}</small>
                  <ListEditor
                    label="型号"
                    items={form.models}
                    onChange={(next) => setProviderField("models", next)}
                    placeholder="型号 ID，例如 qwen-plus"
                    addLabel="添加一个型号"
                  />
                </div>
                <div style={{ display: "grid", gap: 6, marginBottom: 12 }}>
                  <span>能力声明（当前 {form.capabilities.length} 项）</span>
                  <small style={{ color: "#64748b" }}>{PROVIDER_FIELD_HINTS.capabilities}</small>
                  <ListEditor
                    label="能力"
                    items={form.capabilities}
                    onChange={(next) => setProviderField("capabilities", next)}
                    placeholder="例如 chat、vision、tools"
                    addLabel="添加一项能力"
                  />
                </div>
                {providerField("default_model", "默认型号", form.default_model, {
                  list: "provider-default-model-options",
                  placeholder: "留空表示不设兜底型号",
                })}
                <datalist id="provider-default-model-options">
                  {form.models.filter(Boolean).map((name) => (
                    <option key={name} value={name} />
                  ))}
                </datalist>
                <div style={{ display: "grid", gap: 6, marginBottom: 12 }}>
                  <span>备选降级序（有序，当前 {form.fallback_providers.length} 家）</span>
                  <small style={{ color: "#64748b" }}>{PROVIDER_FIELD_HINTS.fallback_providers}</small>
                  {form.fallback_providers.length === 0 && (
                    <small style={{ color: "#64748b" }}>
                      当前 0 家备选：本厂商失败后没有下一家可试，任务直接报错。
                    </small>
                  )}
                  {form.fallback_providers.map((value, index) => (
                    <div
                      key={`fallback-${index}`}
                      style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr) auto", gap: 8, alignItems: "center" }}
                    >
                      <select
                        value={value}
                        aria-label={`备选降级序第 ${index + 1} 家`}
                        onChange={(event) => setFallbackItem(index, event.target.value)}
                      >
                        <option value="">请选择要降级的厂商标识</option>
                        {fallbackCandidates.map((row) => (
                          <option key={row.id} value={row.id}>
                            {index + 1}. {row.id}（{row.name}）{row.enabled ? "" : "— 已停用，降级到它会记 skipped"}
                          </option>
                        ))}
                      </select>
                      <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                        <button type="button" onClick={() => moveFallback(index, -1)} disabled={index === 0}>上移</button>
                        <button
                          type="button"
                          onClick={() => moveFallback(index, 1)}
                          disabled={index === form.fallback_providers.length - 1}
                        >
                          下移
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            setProviderField(
                              "fallback_providers",
                              form.fallback_providers.filter((_, i) => i !== index),
                            )
                          }
                        >
                          删除本家
                        </button>
                      </div>
                    </div>
                  ))}
                  <div>
                    <button
                      type="button"
                      onClick={() => setProviderField("fallback_providers", [...form.fallback_providers, ""])}
                    >
                      添加一家备选
                    </button>
                  </div>
                </div>
                {providerField("reasoning_model_pattern", "推理型号正则", form.reasoning_model_pattern, {
                  placeholder: "留空表示本厂商不下发 reasoning_effort",
                })}
                {providerField("runtime_provider_ref", "运行时引用（OpenCode 侧标识）", form.runtime_provider_ref, {
                  placeholder: "留空即改用部署默认",
                })}
                {providerField("api_token", `API Key${form.tokenConfigured ? "（已配置；留空即保留现有密钥）" : ""}`, form.api_token, {
                  type: "password",
                  autoComplete: "new-password",
                  placeholder: form.tokenConfigured ? "留空以保留现有密钥" : "输入该厂商的 API Key",
                })}
                {!creating && form.tokenConfigured && (
                  <label style={{ display: "grid", gap: 6, marginBottom: 12 }}>
                    <span style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
                      <input
                        type="checkbox"
                        checked={form.clear_api_token}
                        onChange={(event) => setProviderField("clear_api_token", event.target.checked)}
                      />
                      清除已存的厂商级密钥
                    </span>
                    <small style={{ color: "#64748b" }}>{PROVIDER_FIELD_HINTS.clear_api_token}</small>
                  </label>
                )}
                <label style={{ display: "grid", gap: 6, marginBottom: 12 }}>
                  <span style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
                    <input
                      type="checkbox"
                      checked={form.enabled}
                      onChange={(event) => setProviderField("enabled", event.target.checked)}
                    />
                    本行启用
                  </span>
                  <small style={{ color: "#64748b" }}>{PROVIDER_FIELD_HINTS.enabled}</small>
                </label>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                  <button type="submit" disabled={modelProviderSaving}>
                    {modelProviderSaving ? "提交中..." : creating ? "创建厂商" : "保存修改"}
                  </button>
                  <button type="button" onClick={() => setProviderForm(null)} disabled={modelProviderSaving}>
                    取消（关闭表单，不发送请求）
                  </button>
                </div>
              </form>
            );
          })()}
      </section>
      {agents.length > 0 && (
        <section style={{ marginTop: 32, border: "1px solid #ddd", borderRadius: 10, padding: 20 }}>
          <h2>OpenCode 运行时</h2>
          <form onSubmit={saveRuntime}>
            <label style={{ display: "grid", gap: 6, marginBottom: 12 }}>
              Agent
              <select value={runtimeAgentId} onChange={(event) => setRuntimeAgentId(event.target.value)}>
                {agents.map((agent) => (
                  <option key={agent.id} value={agent.id}>{agent.name} ({agent.tenant_id})</option>
                ))}
              </select>
            </label>
            <label style={{ display: "grid", gap: 6, marginBottom: 12 }}>
              工作区相对路径
              <input value={workspacePath} onChange={(event) => setWorkspacePath(event.target.value)} placeholder="default" />
            </label>
            <label style={{ display: "grid", gap: 6, marginBottom: 12 }}>
              OpenCode 内部 URL
              <input value={opencodeUrl} onChange={(event) => setOpencodeUrl(event.target.value)} placeholder="http://opencode:4096" />
            </label>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
              <button type="submit">保存绑定</button>
              <button type="button" onClick={() => loadRuntimeStatus(runtimeAgentId)}>检查状态</button>
              <button type="button" onClick={removeRuntime}>解绑</button>
            </div>
          </form>
          {runtimeState && (
            <p>
              状态：<strong>{RUNTIME_STATUS_LABELS[runtimeState.status] || runtimeState.status}</strong>
              {runtimeState.detail && <span style={{ color: "#b91c1c" }}> — {runtimeState.detail}</span>}
            </p>
          )}
          {runtimeState?.workspace_evidence && (
            <dl style={{ display: "grid", gridTemplateColumns: "minmax(96px, 45%) minmax(0, 1fr)", gap: "4px 16px", fontSize: 14 }}>
              {Object.entries(runtimeState.workspace_evidence).map(([field, value]) => (
                <React.Fragment key={field}>
                  <dt style={{ color: "#64748b" }}>{WORKSPACE_EVIDENCE_LABELS[field] || field}</dt>
                  <dd style={{ margin: 0, wordBreak: "break-all" }}>
                    {field === "consistency"
                      ? WORKSPACE_CONSISTENCY_LABELS[value] || String(value)
                      : value === null || value === ""
                        ? "未上报"
                        : String(value)}
                  </dd>
                </React.Fragment>
              ))}
            </dl>
          )}
          {runtimeMessage && <p role="status">{runtimeMessage}</p>}
        </section>
      )}
      {agents.length > 0 && (
        <section style={{ marginTop: 32 }}>
          <h2>长期记忆</h2>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 12 }}>
            <select value={selectedAgent} onChange={(event) => setSelectedAgent(event.target.value)}>
              {agents.map((agent) => (
                <option key={agent.id} value={agent.id}>{agent.name}（租户 {agent.tenant_id}）</option>
              ))}
            </select>
            <input
              value={memoryText}
              onChange={(event) => setMemoryText(event.target.value)}
              placeholder="添加长期记忆"
              style={{ flex: 1, padding: 8 }}
            />
            <button onClick={addMemory}>添加</button>
          </div>
          {memoryMessage && <p role="status" style={{ color: "#b91c1c" }}>{memoryMessage}</p>}
          <p style={{ color: "#64748b" }}>
            当前 Agent 的长期记忆：共 {memory.length} 条。
            {memory.length === 0 && " 0 表示这个 Agent 还没有写入过长期记忆（不是读取失败）。"}
          </p>
          {memory.map((item) => (
            <article key={item.id} style={{ borderBottom: "1px solid #e5e7eb", padding: "10px 0" }}>
              <span style={{ marginRight: 12, color: "#64748b" }}>{item.scope}</span>
              {item.content}
              <button onClick={() => deleteMemory(item.id)} style={{ float: "right" }}>删除</button>
            </article>
          ))}
        </section>
      )}
    </main>
  );
}

createRoot(document.getElementById("root")).render(<App />);
