import { useEffect, useState } from "react";
import { adminApi, adminErrorText } from "../shared/api/admin.js";
import { RUNTIME_STATUS_LABELS, WORKSPACE_CONSISTENCY_LABELS, WORKSPACE_EVIDENCE_LABELS } from "./labels.js";
import { PAGE, TONE } from "../shared/ui.jsx";

export default function OpenCode({ reloadSeq }) {
  const [agents, setAgents] = useState([]);
  const [agentId, setAgentId] = useState("");
  const [workspacePath, setWorkspacePath] = useState("");
  const [opencodeUrl, setOpencodeUrl] = useState("");
  const [runtimeState, setRuntimeState] = useState(null);
  const [message, setMessage] = useState("");

  async function loadAgents() {
    try {
      const response = await adminApi.listAgents();
      if (!response.ok) {
        setMessage(await adminErrorText(response, "读取 Agent 列表"));
        return;
      }
      const data = await response.json();
      setAgents(data);
      if (data.length && !data.some((agent) => agent.id === agentId)) setAgentId(data[0].id);
    } catch (requestError) {
      setMessage(requestError.message || "读取 Agent 列表失败");
    }
  }

  async function loadStatus(id) {
    if (!id) return;
    setMessage("");
    try {
      const response = await adminApi.getRuntime(id);
      const data = await response.json();
      if (!response.ok) {
        setRuntimeState(null);
        setMessage(data.detail || "无法读取运行时状态");
        return;
      }
      setRuntimeState(data);
      setWorkspacePath(data.workspace_path || "");
      setOpencodeUrl(data.opencode_url || "");
    } catch (requestError) {
      setRuntimeState(null);
      setMessage(requestError.message || "读取运行时状态失败");
    }
  }

  useEffect(() => {
    loadAgents();
  }, [reloadSeq]);

  useEffect(() => {
    if (agentId) loadStatus(agentId);
  }, [agentId, reloadSeq]);

  async function save(event) {
    event.preventDefault();
    if (!agentId) return;
    setMessage("");
    try {
      const response = await adminApi.saveRuntime(agentId, { workspace_path: workspacePath, opencode_url: opencodeUrl });
      const data = await response.json();
      if (!response.ok) {
        setMessage(data.detail || "保存运行时配置失败");
        return;
      }
      await loadStatus(agentId);
      await loadAgents();
      setMessage("运行时配置已保存");
    } catch (requestError) {
      setMessage(requestError.message || "保存运行时配置失败");
    }
  }

  async function remove() {
    if (!agentId) return;
    setMessage("");
    try {
      const response = await adminApi.removeRuntime(agentId);
      if (!response.ok) {
        const data = await response.json();
        setMessage(data.detail || "移除运行时失败");
        return;
      }
      await loadStatus(agentId);
      await loadAgents();
      setMessage("运行时已解绑");
    } catch (requestError) {
      setMessage(requestError.message || "移除运行时失败");
    }
  }

  if (agents.length === 0) return null;

  return (
    <section style={PAGE.section}>
      <h2>OpenCode 运行时</h2>
      <form onSubmit={save}>
        <label style={PAGE.labelBlock}>
          Agent
          <select value={agentId} onChange={(event) => setAgentId(event.target.value)}>
            {agents.map((agent) => (
              <option key={agent.id} value={agent.id}>
                {agent.name} ({agent.tenant_id})
              </option>
            ))}
          </select>
        </label>
        <label style={PAGE.labelBlock}>
          工作区相对路径
          <input value={workspacePath} onChange={(event) => setWorkspacePath(event.target.value)} placeholder="default" />
        </label>
        <label style={PAGE.labelBlock}>
          OpenCode 内部 URL
          <input value={opencodeUrl} onChange={(event) => setOpencodeUrl(event.target.value)} placeholder="http://opencode:4096" />
        </label>
        <div style={PAGE.row}>
          <button type="submit" data-tone="primary">保存绑定</button>
          <button type="button" onClick={() => loadStatus(agentId)}>
            检查状态
          </button>
          <button type="button" onClick={remove}>
            解绑
          </button>
        </div>
      </form>
      {runtimeState && (
        <p>
          状态：<strong>{RUNTIME_STATUS_LABELS[runtimeState.status] || runtimeState.status}</strong>
          {runtimeState.detail && <span style={{ color: TONE.danger }}> — {runtimeState.detail}</span>}
        </p>
      )}
      {runtimeState?.workspace_evidence && (
        <dl style={PAGE.dl}>
          {Object.entries(runtimeState.workspace_evidence).map(([field, value]) => (
            <div key={field} style={{ display: "contents" }}>
              <dt style={{ color: TONE.muted }}>{WORKSPACE_EVIDENCE_LABELS[field] || field}</dt>
              <dd style={{ margin: 0, wordBreak: "break-all" }}>
                {field === "consistency"
                  ? WORKSPACE_CONSISTENCY_LABELS[value] || String(value)
                  : value === null || value === ""
                    ? "未上报"
                    : String(value)}
              </dd>
            </div>
          ))}
        </dl>
      )}
      {message && <p role="status">{message}</p>}
    </section>
  );
}
