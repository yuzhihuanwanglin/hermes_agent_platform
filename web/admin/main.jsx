import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import Dashboard from "../src/admin/Dashboard.jsx";
import OpenCode from "../src/admin/OpenCode.jsx";
import Providers from "../src/admin/Providers.jsx";
import Quotas from "../src/admin/Quotas.jsx";
import Subscriptions from "../src/admin/Subscriptions.jsx";
import Tenants from "../src/admin/Tenants.jsx";
import UsageBoard from "../src/admin/UsageBoard.jsx";
import { KeyBar, PageShell } from "../src/shared/components/PageShell.jsx";
import {
  adminApi,
  adminErrorText,
  clearAdminKey,
  readAdminKey,
  writeAdminKey,
} from "../src/shared/api/admin.js";
import { PAGE, TONE } from "../src/shared/ui.jsx";
import "../src/shared/styles.css";

function AdminApp() {
  const [apiKey, setApiKey] = useState(() => readAdminKey());
  const [savedKey, setSavedKey] = useState(() => readAdminKey());
  const [reloadSeq, setReloadSeq] = useState(0);
  const [tenantSeq, setTenantSeq] = useState(0);
  const [tenants, setTenants] = useState([]);
  const [tenantsError, setTenantsError] = useState("");

  useEffect(() => {
    writeAdminKey(apiKey);
  }, [apiKey]);

  // 租户清单在这里读一次，交给租户管理／用量看板／订阅审批／配额上限四节共用；
  // 四节各自挂载时各读一遍会把同一份清单发四次，也会把失败额度花在同一个答案上。
  useEffect(() => {
    if (!savedKey) {
      setTenants([]);
      setTenantsError("");
      return undefined;
    }
    let alive = true;
    adminApi
      .listTenants()
      .then(async (response) => {
        if (!response.ok) throw new Error(await adminErrorText(response, "读取租户清单"));
        const data = await response.json();
        if (alive) {
          setTenants(Array.isArray(data) ? data : []);
          setTenantsError("");
        }
      })
      .catch((requestError) => {
        if (!alive) return;
        setTenants([]);
        setTenantsError(requestError.message || "读取租户清单失败");
      });
    return () => {
      alive = false;
    };
  }, [savedKey, reloadSeq, tenantSeq]);

  function submit(event) {
    event.preventDefault();
    writeAdminKey(apiKey);
    setSavedKey(apiKey);
    setReloadSeq((seq) => seq + 1);
  }

  function forget() {
    setApiKey("");
    setSavedKey("");
    clearAdminKey();
  }

  function mutated() {
    setReloadSeq((seq) => seq + 1);
  }

  function reloadTenants() {
    setTenantSeq((seq) => seq + 1);
  }

  return (
    <PageShell
      title="管理员后台"
      audience="只给平台运营人员使用：系统总览、租户管理、模型厂商、OpenCode 运行时、用量看板、订阅审批、配额上限。"
      identityLabel="管理员 API Key"
    >
      <KeyBar
        value={apiKey}
        onChange={setApiKey}
        onSubmit={submit}
        submitLabel="查询"
        placeholder="管理员 API Key"
        hint={
          <>
            这把 Key 只写在「{window.location.pathname}」这一页；本页不含租户 API Key 输入框，也不能代租户读取或写入长期记忆、代租户提交订阅申请——申请只能由租户在自己的工作台（/tenant/）提交，本页只负责判定与设上限。
            <button type="button" onClick={forget} style={{ marginLeft: 8 }}>
              清除已存的 Key
            </button>
          </>
        }
      />
      {!savedKey && (
        <section style={PAGE.section}>
          <h2>未授权：这一页还没有填管理员 API Key</h2>
          <p role="status" style={{ color: TONE.muted, marginBottom: 0 }}>
            系统总览、租户管理、模型厂商、OpenCode 运行时、用量看板、订阅审批、配额上限这七节现在都不挂载，也不会向后端发出任何请求——这不是读取失败，是还没有凭据。
            空着页面自动请求只会拿到 401，而后端按来源地址统计被拒绝的认证次数（部署默认值：管理员档 60 秒内 10 次），攒够上限就把这台机器整档限流，让你填了真正的 Key 也读不到东西。
            请在上方输入框粘贴管理员 API Key 并点「查询」，这七节才会挂载并读取。
          </p>
        </section>
      )}
      {savedKey && (
        <>
          <Dashboard reloadSeq={reloadSeq} />
          <Tenants
            tenants={tenants}
            tenantsError={tenantsError}
            onMutated={mutated}
            onReloadTenants={reloadTenants}
          />
          <Providers reloadSeq={reloadSeq} />
          <OpenCode reloadSeq={reloadSeq} />
          <UsageBoard reloadSeq={reloadSeq} tenants={tenants} />
          <Subscriptions reloadSeq={reloadSeq} tenants={tenants} onMutated={mutated} />
          <Quotas reloadSeq={reloadSeq} tenants={tenants} />
        </>
      )}
    </PageShell>
  );
}

createRoot(document.getElementById("root")).render(<AdminApp />);
