import { useEffect, useState } from "react";
import { adminApi, adminErrorText } from "../shared/api/admin.js";
import { USAGE_PERIOD_LABELS, UsageWindow } from "../shared/components/UsageCells.jsx";
import { ErrorLine, Hint, PAGE, SectionTitle, TONE } from "../shared/ui.jsx";

export default function UsageBoard({ reloadSeq, tenants }) {
  const [period, setPeriod] = useState("day");
  const [tenantId, setTenantId] = useState("");
  const [board, setBoard] = useState(null);
  const [error, setError] = useState("");

  async function load() {
    try {
      const response = await adminApi.usageOverview({ period, tenantId });
      if (!response.ok) {
        setBoard(null);
        setError(await adminErrorText(response, "读取用量看板"));
        return;
      }
      setBoard(await response.json());
      setError("");
    } catch (requestError) {
      setBoard(null);
      setError(requestError.message || "读取用量看板失败");
    }
  }

  useEffect(() => {
    load();
  }, [reloadSeq, period, tenantId]);

  return (
    <section style={PAGE.section}>
      <SectionTitle
        title="用量看板"
        intro={
          <>
            数字只来自用量账表 usage_events，一格＝一个「产品 × 租户」；同一份口径也喂给 /metrics 的词元与成本计数器，
            租户在自己工作台读到的「我的用量」用的是同一份聚合，两侧不会对同一批账行报出不同的数。
            这里的金额只累加已定价的账行，未定价的笔数与词元在同格另两列给出，因此金额读低时页面会说清楚原因。
          </>
        }
      />
      <div style={PAGE.rowBaseline}>
        <label style={{ display: "grid", gap: 4 }}>
          <span style={{ color: TONE.muted }}>统计窗口</span>
          <select value={period} onChange={(event) => setPeriod(event.target.value)}>
            {Object.entries(USAGE_PERIOD_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label style={{ display: "grid", gap: 4 }}>
          <span style={{ color: TONE.muted }}>只看某个租户</span>
          <select value={tenantId} onChange={(event) => setTenantId(event.target.value)}>
            <option value="">全部租户</option>
            {tenants.map((tenant) => (
              <option key={tenant.id} value={tenant.id}>
                {tenant.name}
              </option>
            ))}
          </select>
        </label>
      </div>
      <ErrorLine>{error}</ErrorLine>
      {board && (
        <Hint>
          窗口：{board.window_label}；这一窗口返回 {board.cells.length} 格，筛选条件＝
          {board.filters.product_id ? `产品 ${board.filters.product_id}` : "全部产品"}／
          {board.filters.tenant_id ? `租户 ${board.filters.tenant_id}` : "全部租户"}。
        </Hint>
      )}
      <UsageWindow board={board} />
    </section>
  );
}
