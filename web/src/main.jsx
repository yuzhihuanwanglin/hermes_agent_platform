import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";

const api = import.meta.env.VITE_API_URL || "http://localhost:8000";

function App() {
  const [key, setKey] = useState(localStorage.getItem("hermes-admin-key") || "");
  const [overview, setOverview] = useState(null);
  const [error, setError] = useState("");
  const [agents, setAgents] = useState([]);
  const [selectedAgent, setSelectedAgent] = useState("");
  const [memory, setMemory] = useState([]);
  const [memoryText, setMemoryText] = useState("");
  const [runtimeAgents, setRuntimeAgents] = useState([]);
  const [runtimeAgentId, setRuntimeAgentId] = useState("");
  const [workspacePath, setWorkspacePath] = useState("");
  const [opencodeUrl, setOpencodeUrl] = useState("");
  const [runtimeState, setRuntimeState] = useState(null);
  const [runtimeMessage, setRuntimeMessage] = useState("");

  async function load() {
    setError("");
    localStorage.setItem("hermes-admin-key", key);
    const response = await fetch(`${api}/v1/admin/overview`, {
      headers: { Authorization: `Bearer ${key}` },
    });
    if (!response.ok) {
      setOverview(null);
      setError("管理员 Key 无效");
      return;
    }
    setOverview(await response.json());
    await Promise.all([loadAgents(key), loadRuntimeAgents(key)]);
  }

  async function loadAgents(apiKey) {
    const response = await fetch(`${api}/v1/agents`, {
      headers: { Authorization: `Bearer ${apiKey}` },
    });
    if (response.ok) {
      const data = await response.json();
      setAgents(data);
      if (data.length && !selectedAgent) setSelectedAgent(data[0].id);
    }
  }

  async function loadRuntimeAgents(apiKey) {
    try {
      const response = await fetch(`${api}/v1/admin/agents`, {
        headers: { Authorization: `Bearer ${apiKey}` },
      });
      if (!response.ok) {
        setRuntimeAgents([]);
        setRuntimeMessage("无法读取 Agent 运行时配置");
        return;
      }
      const data = await response.json();
      setRuntimeAgents(data);
      if (data.length && !data.some((agent) => agent.id === runtimeAgentId)) {
        setRuntimeAgentId(data[0].id);
      }
    } catch (requestError) {
      setRuntimeAgents([]);
      setRuntimeMessage(requestError.message || "读取 Agent 运行时配置失败");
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
      await loadRuntimeAgents(key);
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
      await loadRuntimeAgents(key);
      setRuntimeMessage("运行时已解绑");
    } catch (requestError) {
      setRuntimeMessage(requestError.message || "移除运行时失败");
    }
  }

  async function loadMemory() {
    if (!selectedAgent) return;
    const response = await fetch(`${api}/v1/memory?agent_id=${selectedAgent}`, {
      headers: { Authorization: `Bearer ${key}` },
    });
    if (response.ok) setMemory((await response.json()).data);
  }

  async function addMemory() {
    if (!selectedAgent || !memoryText.trim()) return;
    await fetch(`${api}/v1/memory`, {
      method: "POST",
      headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
      body: JSON.stringify({ agent_id: selectedAgent, content: memoryText, scope: "long_term" }),
    });
    setMemoryText("");
    await loadMemory();
  }

  async function deleteMemory(memoryId) {
    await fetch(`${api}/v1/memory/${memoryId}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${key}` },
    });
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
          {Object.entries(overview).map(([label, value]) => (
            <article key={label} style={{ border: "1px solid #ddd", borderRadius: 10, padding: 20 }}>
              <div style={{ color: "#64748b" }}>{label}</div>
              <strong style={{ fontSize: 28 }}>{value}</strong>
            </article>
          ))}
        </section>
      )}
      {runtimeAgents.length > 0 && (
        <section style={{ marginTop: 32, border: "1px solid #ddd", borderRadius: 10, padding: 20 }}>
          <h2>OpenCode 运行时</h2>
          <form onSubmit={saveRuntime}>
            <label style={{ display: "grid", gap: 6, marginBottom: 12 }}>
              Agent
              <select value={runtimeAgentId} onChange={(event) => setRuntimeAgentId(event.target.value)}>
                {runtimeAgents.map((agent) => (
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
              状态：<strong>{runtimeState.status}</strong>
              {runtimeState.detail && <span style={{ color: "#b91c1c" }}> — {runtimeState.detail}</span>}
            </p>
          )}
          {runtimeMessage && <p role="status">{runtimeMessage}</p>}
        </section>
      )}
      {agents.length > 0 && (
        <section style={{ marginTop: 32 }}>
          <h2>长期记忆</h2>
          <div style={{ display: "flex", gap: 8, marginBottom: 12 }}>
            <select value={selectedAgent} onChange={(event) => setSelectedAgent(event.target.value)}>
              {agents.map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
            </select>
            <input
              value={memoryText}
              onChange={(event) => setMemoryText(event.target.value)}
              placeholder="添加长期记忆"
              style={{ flex: 1, padding: 8 }}
            />
            <button onClick={addMemory}>添加</button>
          </div>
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
