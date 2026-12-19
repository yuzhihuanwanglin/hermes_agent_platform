import { useEffect, useState } from "react";
import { adminApi, adminErrorText } from "../shared/api/admin.js";
import { OVERVIEW_HINTS, OVERVIEW_LABELS } from "./labels.js";
import { TONE } from "../shared/ui.jsx";

export default function Dashboard({ reloadSeq }) {
  const [overview, setOverview] = useState(null);
  const [capacityAlerts, setCapacityAlerts] = useState([]);
  const [error, setError] = useState("");

  async function load() {
    setError("");
    try {
      const response = await adminApi.overview();
      if (!response.ok) {
        setOverview(null);
        setError(await adminErrorText(response, "读取总览"));
        return;
      }
      const data = await response.json();
      setOverview(data);
      setCapacityAlerts(Array.isArray(data.capacity_alerts) ? data.capacity_alerts : []);
    } catch (requestError) {
      setOverview(null);
      setError(requestError.message || "读取总览失败");
    }
  }

  useEffect(() => {
    load();
  }, [reloadSeq]);

  return (
    <>
      {error && (
        <p style={{ color: TONE.danger }} role="alert">
          {error}
        </p>
      )}
      {overview && (
        <section style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(180px,1fr))", gap: 16 }}>
          {Object.entries(overview)
            .filter(([, value]) => typeof value === "number" || typeof value === "string")
            .map(([label, value]) => (
              <article key={label} style={{ border: "1px solid #ddd", borderRadius: 10, padding: 20 }}>
                <div style={{ color: TONE.muted }}>{OVERVIEW_LABELS[label] || label}</div>
                <strong style={{ fontSize: 28 }}>{value}</strong>
                {OVERVIEW_HINTS[label] && (
                  <div style={{ color: TONE.faint, fontSize: 12, marginTop: 6 }}>{OVERVIEW_HINTS[label]}</div>
                )}
              </article>
            ))}
        </section>
      )}
      {overview && (
        <p style={{ color: capacityAlerts.length ? TONE.danger : TONE.muted }}>
          OpenCode 运行时容量告警：当前 {capacityAlerts.length} 个。
          {capacityAlerts.length === 0
            ? " 0 表示已绑定 OpenCode 的 Agent 中，没有任何一个活跃任务数达到并发上限的 80%。"
            : ` ${capacityAlerts
                .map(
                  (alert) =>
                    `${alert.agent_name}：活跃 ${alert.active_tasks}／上限 ${alert.limit}（${
                      alert.severity === "critical" ? "已达上限" : "接近上限"
                    }）`,
                )
                .join("；")}`}
        </p>
      )}
    </>
  );
}
