import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import Dashboard from "../src/admin/Dashboard.jsx";
import OpenCode from "../src/admin/OpenCode.jsx";
import Providers from "../src/admin/Providers.jsx";
import Tenants from "../src/admin/Tenants.jsx";
import { KeyBar, PageShell } from "../src/shared/components/PageShell.jsx";
import { clearAdminKey, readAdminKey, writeAdminKey } from "../src/shared/api/admin.js";
import "../src/shared/styles.css";

function AdminApp() {
  const [apiKey, setApiKey] = useState(() => readAdminKey());
  const [reloadSeq, setReloadSeq] = useState(0);

  useEffect(() => {
    writeAdminKey(apiKey);
  }, [apiKey]);

  function submit(event) {
    event.preventDefault();
    writeAdminKey(apiKey);
    setReloadSeq((seq) => seq + 1);
  }

  function forget() {
    setApiKey("");
    clearAdminKey();
  }

  return (
    <PageShell title="管理员后台" audience="只给平台运营人员使用：系统总览、租户管理、模型厂商、OpenCode 运行时。" identityLabel="管理员 API Key">
      <KeyBar
        value={apiKey}
        onChange={setApiKey}
        onSubmit={submit}
        submitLabel="查询"
        placeholder="管理员 API Key"
        hint={
          <>
            这把 Key 只写在「{window.location.pathname}」这一页；本页不含租户 API Key 输入框，也不能代租户读取或写入长期记忆。
            <button type="button" onClick={forget} style={{ marginLeft: 8 }}>
              清除已存的 Key
            </button>
          </>
        }
      />
      <Dashboard reloadSeq={reloadSeq} />
      <Tenants reloadSeq={reloadSeq} onMutated={() => setReloadSeq((seq) => seq + 1)} />
      <Providers reloadSeq={reloadSeq} />
      <OpenCode reloadSeq={reloadSeq} />
    </PageShell>
  );
}

createRoot(document.getElementById("root")).render(<AdminApp />);
