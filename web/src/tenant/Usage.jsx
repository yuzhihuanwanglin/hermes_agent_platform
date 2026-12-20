import { useEffect, useState } from "react";
import { tenantApi, tenantErrorText } from "../shared/api/tenant.js";
import { USAGE_PERIOD_LABELS, UsageWindow } from "../shared/components/UsageCells.jsx";
import { ErrorLine, Hint, PAGE, SectionTitle, TONE } from "../shared/ui.jsx";

export default function Usage({ reloadSeq }) {
  const [period, setPeriod] = useState("day");
  const [view, setView] = useState(null);
  const [error, setError] = useState("");

  async function load() {
    try {
      const response = await tenantApi.myUsage(period);
      if (!response.ok) {
        setView(null);
        setError(await tenantErrorText(response, "读取我的用量"));
        return;
      }
      setView(await response.json());
      setError("");
    } catch (requestError) {
      setView(null);
      setError(requestError.message || "读取我的用量失败");
    }
  }

  useEffect(() => {
    load();
  }, [reloadSeq, period]);

  return (
    <section style={PAGE.section}>
      <SectionTitle
        title="我的用量"
        intro={
          <>
            这是本租户自己的账行读数：租户身份从这把 API Key 判定，页面不传租户标识，因此读不到别的租户。
            两个窗口跑的是与管理员用量看板同一份聚合，两侧不会对同一批调用报出不同的数。
            这里只有「已经花了多少」，没有额度也没有账单：上限由平台运营在后台按「租户 × 产品 × 窗口」设定，
            金额只累加已定价的产品，未定价的笔数与词元在同格另两列给出。
          </>
        }
      />
      <div style={PAGE.rowBaseline}>
        <label style={{ display: "grid", gap: 4 }}>
          <span style={{ color: TONE.muted }}>统计窗口（与配额判定用的是同一个窗口口径）</span>
          <select value={period} onChange={(event) => setPeriod(event.target.value)}>
            {Object.entries(USAGE_PERIOD_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <button type="button" onClick={load}>
          重新读取
        </button>
      </div>
      <ErrorLine>{error}</ErrorLine>
      {view && (
        <Hint>
          本租户标识 {view.tenant_id}；窗口按上面选定的「{USAGE_PERIOD_LABELS[period]}」计量，
          下面两栏分别是「当前配额窗口」与「按同一窗口口径往前滚动 30 天」。
        </Hint>
      )}
      {view && (
        <div style={{ display: "grid", gap: 20, marginTop: 12 }}>
          <article style={PAGE.card}>
            <h3 style={{ marginTop: 0 }}>当前{period === "day" ? "自然日" : "自然月"}（配额判定看的就是这一栏）</h3>
            <p style={{ color: TONE.muted, fontSize: 13, marginBottom: 8 }}>
              窗口区间 {view.current.window_label}；返回 {view.current.cells.length} 格（一格＝一个产品）。
            </p>
            <UsageWindow board={view.current} totalsLabel="本租户在本窗口的合计" />
          </article>
          <article style={PAGE.card}>
            <h3 style={{ marginTop: 0 }}>最近 30 天（滚动窗口，不看配额边界）</h3>
            <p style={{ color: TONE.muted, fontSize: 13, marginBottom: 8 }}>
              窗口区间 {view.last_30_days.window_label}；返回 {view.last_30_days.cells.length} 格。
              这一栏与上一栏的窗口长度可能不同（自然日月窗 vs 固定 30 天），两栏数字不等是正常读数，不是记账冲突。
            </p>
            <UsageWindow board={view.last_30_days} totalsLabel="本租户最近 30 天合计" />
          </article>
        </div>
      )}
    </section>
  );
}
