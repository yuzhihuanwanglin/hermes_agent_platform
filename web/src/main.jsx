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
    await loadAgents(key);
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
