import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import Agents from "../src/tenant/Agents.jsx";
import Marketplace from "../src/tenant/Marketplace.jsx";
import Memory from "../src/tenant/Memory.jsx";
import { KeyBar, PageShell } from "../src/shared/components/PageShell.jsx";
import { clearTenantKey, readTenantKey, tenantApi, writeTenantKey } from "../src/shared/api/tenant.js";
import { TONE } from "../src/shared/ui.jsx";
import "../src/shared/styles.css";

function TenantApp() {
  const [tenantKey, setTenantKey] = useState(() => readTenantKey());
  const [agents, setAgents] = useState([]);
  const [error, setError] = useState("");
  const [reloadSeq, setReloadSeq] = useState(0);

  async function loadAgents() {
    setError("");
    try {
      const response = await tenantApi.listAgents();
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        setAgents([]);
        setError(data.detail || "租户 API Key 无效，无法读取 Agent");
        return;
      }
      setAgents(Array.isArray(data) ? data : []);
      if (data.length === 0) setError("该租户还没有 Agent：先在租户侧创建 Agent，这两个小节才会出现内容。");
    } catch (requestError) {
      setAgents([]);
      setError(requestError.message || "读取 Agent 失败");
    }
  }

  useEffect(() => {
    writeTenantKey(tenantKey);
  }, [tenantKey]);

  useEffect(() => {
    if (readTenantKey()) loadAgents();
  }, []);

  function submit(event) {
    event.preventDefault();
    writeTenantKey(tenantKey);
    setReloadSeq((seq) => seq + 1);
    loadAgents();
  }

  function forget() {
    setTenantKey("");
    setAgents([]);
    setError("");
    clearTenantKey();
  }

  return (
    <PageShell
      title="租户工作台"
      audience="租户自己的工作空间：Agent 模型与 API Token、长期记忆、模型广场订阅申请。"
      identityLabel="租户 API Key"
    >
      <KeyBar
        value={tenantKey}
        onChange={setTenantKey}
        onSubmit={submit}
        submitLabel="读取我的 Agent"
        placeholder="租户 API Key"
        hint={
          <>
            这把 Key 只写在本页；本页不含管理员 Key 输入框，也读不到租户管理、模型厂商与运行时管理。
            <button type="button" onClick={forget} style={{ marginLeft: 8 }}>
              清除已存的 Key
            </button>
          </>
        }
        error={error}
      />
      {agents.length > 0 && (
        <p style={{ color: TONE.muted }}>
          当前读到 {agents.length} 个 Agent：下面两个小节都按这里选中的 Agent 读写，全部请求只用租户 API Key 认证。
        </p>
      )}
      <Agents agents={agents} reloadSeq={reloadSeq} />
      <Memory agents={agents} reloadSeq={reloadSeq} />
      <Marketplace reloadSeq={reloadSeq} />
    </PageShell>
  );
}

createRoot(document.getElementById("root")).render(<TenantApp />);
