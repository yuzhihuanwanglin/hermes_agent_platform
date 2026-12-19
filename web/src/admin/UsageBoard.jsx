import { useEffect, useState } from "react";
import { adminApi, adminErrorText } from "../shared/api/admin.js";
import {
  USAGE_HINTS,
  USAGE_LABELS,
  USAGE_PERIOD_LABELS,
  usageCellTitle,
} from "./labels.js";
import { ErrorLine, Hint, PAGE, SectionTitle, TONE } from "../shared/ui.jsx";

const HIDDEN_KEYS = ["product_id", "tenant_id"];
const NAME_KEYS = ["product_name", "tenant_name", "currency"];
const MONEY_KEY = "cost_minor_units";

function usageValue(key, cell, mixed) {
  const value = cell[key];
  if (key === MONEY_KEY) {
    if (mixed) return `${value}（跨产品相加，各按其币种的最小单位）`;
    return `${value} ${cell.currency || "（币种未知）"}`;
  }
  if (key.endsWith("_ms")) return `${value} 毫秒`;
  if (value === null || value === undefined || value === "") return "—";
  return String(value);
}

function CellList({ cell, mixed }) {
  return (
    <dl style={{ ...PAGE.dl, fontWeight: mixed ? 600 : 400 }}>
      {Object.keys(cell)
        .filter((key) => !HIDDEN_KEYS.includes(key) && !(mixed && NAME_KEYS.includes(key)))
        .map((key) => (
          <div key={key} style={{ display: "contents" }}>
            <dt style={{ color: TONE.muted }}>{USAGE_LABELS[key] || key}</dt>
            <dd style={{ margin: 0, wordBreak: "break-word" }}>
              {usageValue(key, cell, mixed)}
              {USAGE_HINTS[key] && (
                <div style={{ color: TONE.faint, fontSize: 12 }}>{USAGE_HINTS[key]}</div>
              )}
            </dd>
          </div>
        ))}
    </dl>
  );
}

export default function UsageBoard({ reloadSeq }) {
  const [period, setPeriod] = useState("day");
  const [tenantId, setTenantId] = useState("");
  const [board, setBoard] = useState(null);
  const [tenants, setTenants] = useState([]);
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

  async function loadTenants() {
    try {
      const response = await adminApi.listTenants();
      const data = response.ok ? await response.json() : [];
      setTenants(Array.isArray(data) ? data : []);
    } catch (requestError) {
      setTenants([]);
    }
  }

  useEffect(() => {
    load();
  }, [reloadSeq, period, tenantId]);

  useEffect(() => {
    loadTenants();
  }, [reloadSeq]);

  return (
    <section style={PAGE.section}>
      <SectionTitle
        title="用量看板"
        intro={
          <>
            数字只来自用量账表 usage_events，一格＝一个「产品 × 租户」；同一份口径也喂给 /metrics 的词元与成本计数器。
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
      {board && board.cells.length === 0 && (
        <p style={{ color: TONE.muted }}>
          这一窗口内 0 格＝usage_events 里这段时间没有已落账的调用。0 格不代表网关关闭或配额未生效，只代表没有账行。
        </p>
      )}
      {board && (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit,minmax(300px,1fr))",
            gap: 16,
            marginTop: 16,
          }}
        >
          <article style={{ ...PAGE.card, background: "#f8fafc" }}>
            <strong>合计（本窗口全部格）</strong>
            <CellList cell={board.totals} mixed />
          </article>
          {board.cells.map((cell) => (
            <article key={`${cell.product_id || "unlisted"}-${cell.tenant_id}`} style={PAGE.card}>
              <strong>{usageCellTitle(cell)}</strong>
              <CellList cell={cell} />
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
