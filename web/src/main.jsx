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
      return;
    }
    const data = await response.json();
    setOverview(data);
    const alerts = Array.isArray(data.capacity_alerts) ? data.capacity_alerts : [];
    setCapacityAlerts(alerts);
    await loadAdminAgents(key);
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
      <div style={{ display: "flex", gap: 8, marginBottom: 24 }}>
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
        <h2>Agent 模型与 API Token</h2>
        <p style={{ color: "#64748b" }}>
          平台默认模型由管理员配置。也可以为每个 Agent 单独选择服务商、模型并设置 Token。
          Token 仅在保存时发送，不会保存在浏览器或再次显示。
        </p>
        <form onSubmit={loadProviderAgentList} style={{ display: "flex", gap: 8, marginBottom: 16 }}>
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
            <div style={{ display: "flex", gap: 8 }}>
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
            <dl style={{ display: "grid", gridTemplateColumns: "max-content 1fr", gap: "4px 16px", fontSize: 14 }}>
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
          <div style={{ display: "flex", gap: 8, marginBottom: 12 }}>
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
