import { useEffect, useState } from "react";
import { tenantApi, tenantErrorText } from "../shared/api/tenant.js";
import { PAGE, TONE } from "../shared/ui.jsx";

export default function Agents({ agents, reloadSeq }) {
  const [options, setOptions] = useState([]);
  const [agentId, setAgentId] = useState("");
  const [provider, setProvider] = useState("platform");
  const [savedProvider, setSavedProvider] = useState("platform");
  const [model, setModel] = useState("");
  const [modelTier, setModelTier] = useState("auto");
  const [modelToken, setModelToken] = useState("");
  const [tokenConfigured, setTokenConfigured] = useState(false);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    if (!agents.length) return;
    if (!agents.some((agent) => agent.id === agentId)) setAgentId(agents[0].id);
  }, [agents, reloadSeq]);

  async function loadOptions() {
    try {
      const response = await tenantApi.listProviderOptions();
      const data = await response.json();
      if (!response.ok) {
        setMessage(data.detail || "无法读取服务商和模型列表");
        return;
      }
      setOptions(data.providers || []);
    } catch (requestError) {
      setMessage(requestError.message || "无法读取服务商和模型列表");
    }
  }

  useEffect(() => {
    loadOptions();
  }, []);

  async function loadModelProvider(id) {
    if (!id) return;
    setMessage("");
    setModelToken("");
    setLoading(true);
    try {
      const response = await tenantApi.getModelProvider(id);
      const data = await response.json();
      if (!response.ok) {
        setMessage(await tenantErrorText(response, "读取模型配置"));
        return;
      }
      setProvider(data.provider);
      setSavedProvider(data.provider);
      setModel(data.model);
      setModelTier(data.model_tier || "auto");
      setTokenConfigured(data.api_token_configured);
    } catch (requestError) {
      setMessage(requestError.message || "读取模型配置失败");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (agentId) loadModelProvider(agentId);
  }, [agentId, reloadSeq]);

  async function save(event) {
    event.preventDefault();
    if (!agentId) return;
    setMessage("");
    const body = { provider, model: model.trim(), model_tier: modelTier };
    if (provider !== "platform" && modelToken) body.api_token = modelToken;
    try {
      const response = await tenantApi.saveModelProvider(agentId, body);
      const data = await response.json();
      if (!response.ok) {
        setMessage(await tenantErrorText(response, "保存模型配置"));
        return;
      }
      setSavedProvider(data.provider);
      setModel(data.model);
      setModelTier(data.model_tier || "auto");
      setTokenConfigured(data.api_token_configured);
      setModelToken("");
      setMessage("模型服务配置已保存");
    } catch (requestError) {
      setMessage(requestError.message || "保存模型配置失败");
    }
  }

  if (!agents.length) return null;

  return (
    <section style={PAGE.section}>
      <h2>Agent 模型与 API Token</h2>
      <p style={{ color: TONE.muted }}>
        平台默认模型由管理员配置，这里只改你自己 Agent 的服务商、模型与 Token。Token
        仅在保存时发送，不会保存在浏览器或再次显示。
      </p>
      <form onSubmit={save}>
        <label style={PAGE.labelBlock}>
          Agent
          <select
            value={agentId}
            onChange={async (event) => {
              setTokenConfigured(false);
              setModelToken("");
              setAgentId(event.target.value);
            }}
          >
            {agents.map((agent) => (
              <option key={agent.id} value={agent.id}>
                {agent.name}
              </option>
            ))}
          </select>
        </label>
        <label style={PAGE.labelBlock}>
          模型服务商
          <select
            value={provider}
            onChange={(event) => {
              setProvider(event.target.value);
              setModelToken("");
            }}
          >
            {options.map((option) => (
              <option key={option.id} value={option.id}>
                {option.name}
              </option>
            ))}
          </select>
        </label>
        <label style={PAGE.labelBlock}>
          模型
          <input
            list={`models-${provider}`}
            value={model}
            onChange={(event) => setModel(event.target.value)}
            placeholder="例如 qwen-plus 或 deepseek-chat"
            required
          />
          <datalist id={`models-${provider}`}>
            {(options.find((option) => option.id === provider)?.models || []).map((name) => (
              <option key={name} value={name} />
            ))}
          </datalist>
          <small style={{ color: TONE.muted }}>可选择建议项，也可以填写该服务商支持的其他模型 ID。</small>
        </label>
        <label style={PAGE.labelBlock}>
          推理档位
          <select value={modelTier} onChange={(event) => setModelTier(event.target.value)}>
            <option value="auto">自动（按任务复杂度）</option>
            <option value="standard">Standard（模型默认推理）</option>
            <option value="high">High（高推理）</option>
            <option value="max">Max（最大推理）</option>
          </select>
          <small style={{ color: TONE.muted }}>
            自动按当前模型选推理强度：分析/比较/规划或提示词达到 500 字用 High；架构/根因/跨模块或达到 1800 字用 Max；其余用
            Standard。模型能力未确认时回退为模型默认推理。
          </small>
        </label>
        {provider !== "platform" && (
          <label style={PAGE.labelBlock}>
            API Token {tokenConfigured && savedProvider === provider ? "（已配置；留空则保留现有 Token）" : ""}
            <input
              type="password"
              autoComplete="new-password"
              value={modelToken}
              onChange={(event) => setModelToken(event.target.value)}
              placeholder={tokenConfigured && savedProvider === provider ? "留空以保留当前 Token" : "输入此 Agent 专用 Token"}
              required={!tokenConfigured || savedProvider !== provider}
            />
          </label>
        )}
        <button type="submit" data-tone="primary" disabled={!agentId || loading}>
          {loading ? "读取中..." : "保存模型配置"}
        </button>
      </form>
      {message && <p role="status">{message}</p>}
    </section>
  );
}
