import { useEffect, useState } from "react";
import { tenantApi } from "../shared/api/tenant.js";
import { PAGE, TONE } from "../shared/ui.jsx";

export default function Memory({ agents, reloadSeq }) {
  const [agentId, setAgentId] = useState("");
  const [items, setItems] = useState([]);
  const [text, setText] = useState("");
  const [message, setMessage] = useState("");

  useEffect(() => {
    if (!agents.length) return;
    if (!agents.some((agent) => agent.id === agentId)) setAgentId(agents[0].id);
  }, [agents, reloadSeq]);

  async function load(id) {
    if (!id) return;
    setMessage("");
    const response = await tenantApi.listMemory(id);
    if (!response.ok) {
      setItems([]);
      const data = await response.json().catch(() => ({}));
      setMessage(data.detail || `读取记忆失败（HTTP ${response.status}）`);
      return;
    }
    const data = await response.json().catch(() => ({}));
    setItems(Array.isArray(data.data) ? data.data : []);
  }

  useEffect(() => {
    if (agentId) load(agentId);
  }, [agentId, reloadSeq]);

  async function add() {
    if (!agentId || !text.trim()) return;
    setMessage("");
    const response = await tenantApi.addMemory({ agent_id: agentId, content: text, scope: "long_term" });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      setMessage(data.detail || `添加记忆失败（HTTP ${response.status}）`);
      return;
    }
    setText("");
    await load(agentId);
  }

  async function remove(memoryId) {
    setMessage("");
    const response = await tenantApi.deleteMemory(memoryId);
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      setMessage(data.detail || `删除记忆失败（HTTP ${response.status}）`);
      return;
    }
    await load(agentId);
  }

  if (!agents.length) return null;

  return (
    <section style={PAGE.section}>
      <h2>长期记忆</h2>
      <p style={{ color: TONE.muted }}>
        这里读写的是本租户自己的长期记忆，只用页面顶部的租户 API Key 认证；管理员 Key 无法进入这条接口。
      </p>
      <div style={{ ...PAGE.row, marginBottom: 12 }}>
        <select value={agentId} onChange={(event) => setAgentId(event.target.value)}>
          {agents.map((agent) => (
            <option key={agent.id} value={agent.id}>
              {agent.name}（租户 {agent.tenant_id}）
            </option>
          ))}
        </select>
        <input
          value={text}
          onChange={(event) => setText(event.target.value)}
          placeholder="添加长期记忆"
          style={{ flex: 1, padding: 8 }}
        />
        <button type="button" data-tone="primary" onClick={add}>添加</button>
      </div>
      {message && (
        <p role="status" style={{ color: TONE.danger }}>
          {message}
        </p>
      )}
      <p style={{ color: TONE.muted }}>
        当前 Agent 的长期记忆：共 {items.length} 条。
        {items.length === 0 && " 0 表示这个 Agent 还没有写入过长期记忆（不是读取失败）。"}
      </p>
      {items.map((item) => (
        <article key={item.id} style={{ borderBottom: "1px solid var(--line-soft)", padding: "10px 0" }}>
          <span style={{ marginRight: 12, color: TONE.muted }}>{item.scope}</span>
          {item.content}
          <button type="button" data-tone="danger" onClick={() => remove(item.id)} style={{ float: "right" }}>
            删除
          </button>
        </article>
      ))}
    </section>
  );
}
