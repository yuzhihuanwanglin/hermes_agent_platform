import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import Agents from "../src/tenant/Agents.jsx";
import Marketplace from "../src/tenant/Marketplace.jsx";
import Memory from "../src/tenant/Memory.jsx";
import Usage from "../src/tenant/Usage.jsx";
import { KeyBar, PageShell } from "../src/shared/components/PageShell.jsx";
import { clearTenantKey, readTenantKey, tenantApi, tenantErrorText, writeTenantKey } from "../src/shared/api/tenant.js";
import { PAGE, TONE } from "../src/shared/ui.jsx";
import "../src/shared/styles.css";

function TenantApp() {
  const [tenantKey, setTenantKey] = useState(() => readTenantKey());
  const [savedKey, setSavedKey] = useState(() => readTenantKey());
  const [agents, setAgents] = useState([]);
  const [error, setError] = useState("");
  const [reloadSeq, setReloadSeq] = useState(0);

  useEffect(() => {
    writeTenantKey(tenantKey);
  }, [tenantKey]);

  async function loadAgents() {
    setError("");
    try {
      const response = await tenantApi.listAgents();
      if (!response.ok) {
        setAgents([]);
        setError(await tenantErrorText(response, "读取 Agent 列表"));
        return;
      }
      const data = await response.json();
      setAgents(Array.isArray(data) ? data : []);
      if (data.length === 0) setError("该租户还没有 Agent：先在租户侧创建 Agent，这两个小节才会出现内容。");
    } catch (requestError) {
      setAgents([]);
      setError(requestError.message || "读取 Agent 失败");
    }
  }

  // 没有凭据时四个小节都不挂载：缺 Key 时发出去的请求必然被拒，攒够上限还会让这台机器整档限流。
  useEffect(() => {
    if (!savedKey) {
      setAgents([]);
      setError("");
      return;
    }
    loadAgents();
  }, [savedKey, reloadSeq]);

  function submit(event) {
    event.preventDefault();
    writeTenantKey(tenantKey);
    setSavedKey(tenantKey);
    setReloadSeq((seq) => seq + 1);
  }

  function forget() {
    setTenantKey("");
    setSavedKey("");
    setAgents([]);
    setError("");
    clearTenantKey();
  }

  return (
    <PageShell
      title="租户工作台"
      audience="租户自己的工作空间：Agent 模型与 API Token、长期记忆、模型广场订阅申请、本租户的用量读数。"
      identityLabel="租户 API Key"
      keyValue={savedKey}
    >
      <KeyBar
        value={tenantKey}
        onChange={setTenantKey}
        onSubmit={submit}
        submitLabel="读取我的 Agent"
        placeholder="租户 API Key"
        savedValue={savedKey}
        hint={
          <>
            这把 Key 只写在本页；本页不含管理员 Key 输入框，也读不到租户管理、模型厂商与运行时管理。
            <button
              type="button"
              data-tone={savedKey ? "danger" : undefined}
              onClick={forget}
              style={{ marginLeft: 8 }}
            >
              清除已存的 Key
            </button>
          </>
        }
        error={error}
      />
      {!savedKey && (
        <section style={PAGE.section}>
          <h2>未授权：这一页还没有填租户 API Key</h2>
          <p role="status" style={{ color: TONE.muted, marginBottom: 0 }}>
            下面四个小节（Agent 模型与 API Token、长期记忆、模型广场与订阅、我的用量）现在都不挂载，也不会向后端发出任何请求。
            这不是读取失败，是还没有凭据：后端从这把 Key 判定你是哪个租户，没有它每一次读取都只会被拒。
            空着发请求还要付出代价——这台机器每被拒一次都计入失败认证次数，攒到上限会在一段时间内连有效 Key 也被限流
            （部署默认值：租户档 60 秒内 30 次）。请在上方填入 Key 并点「读取我的 Agent」。
          </p>
        </section>
      )}
      {savedKey && (
        <>
          {agents.length > 0 && (
            <p style={{ color: TONE.muted }}>
              当前读到 {agents.length} 个 Agent：下面两个小节都按这里选中的 Agent 读写，全部请求只用租户 API Key 认证。
            </p>
          )}
          <Agents agents={agents} reloadSeq={reloadSeq} />
          <Memory agents={agents} reloadSeq={reloadSeq} />
          <Marketplace reloadSeq={reloadSeq} />
          <Usage reloadSeq={reloadSeq} />
        </>
      )}
    </PageShell>
  );
}

createRoot(document.getElementById("root")).render(<TenantApp />);
