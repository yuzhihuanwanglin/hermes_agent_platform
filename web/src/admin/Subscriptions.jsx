import { useEffect, useState } from "react";
import { adminApi, adminErrorText } from "../shared/api/admin.js";
import { SUBSCRIPTION_FIELD_HINTS, SUBSCRIPTION_STATUS_LABELS } from "./labels.js";
import { ErrorLine, Hint, PAGE, SectionTitle, StatusLine, TONE } from "../shared/ui.jsx";

const FILTERS = [
  ["", "全部申请"],
  ["pending", "只看待审批"],
  ["approved", "只看已通过"],
  ["rejected", "只看已驳回"],
];

function priceNote(row) {
  return row.priced
    ? `该产品已配单价，账单按 ${row.currency} 的最小货币单位计。`
    : `该产品未配单价（priced 为 false）：调用照常放行，但用量看板的金额列会把这笔记成「未记账」，不代表免费。`;
}

export default function Subscriptions({ reloadSeq, onMutated }) {
  const [status, setStatus] = useState("pending");
  const [rows, setRows] = useState([]);
  const [tenants, setTenants] = useState([]);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState("");

  async function load() {
    try {
      const response = await adminApi.listSubscriptions(status);
      if (!response.ok) {
        setRows([]);
        setError(await adminErrorText(response, "读取订阅申请"));
        return;
      }
      const data = await response.json();
      setRows(Array.isArray(data) ? data : []);
      setError("");
    } catch (requestError) {
      setRows([]);
      setError(requestError.message || "读取订阅申请失败");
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
  }, [reloadSeq, status]);

  useEffect(() => {
    loadTenants();
  }, [reloadSeq]);

  function tenantName(id) {
    const hit = tenants.find((item) => item.id === id);
    return hit ? hit.name : "（该租户不在租户列表里，可能已删除）";
  }

  async function decide(row, decision) {
    setMessage("");
    setBusy(`${row.id}:${decision}`);
    try {
      const response = await adminApi.decideSubscription(row.id, decision);
      if (response.status === 409) {
        const body = await response.json().catch(() => ({}));
        setMessage(
          `这条申请没有被改动：后端返回 409，说它已由「${
            (body.detail || "").match(/decided as '(\w+)'/)?.[1] || row.status
          }」定案。一张申请只能判一次，要改变结论请在配额那节调整上限。后端原文：${body.detail || ""}`,
        );
        await load();
        return;
      }
      if (!response.ok) {
        setMessage(await adminErrorText(response, decision === "approve" ? "通过申请" : "驳回申请"));
        return;
      }
      const saved = await response.json();
      await load();
      onMutated?.();
      setMessage(
        decision === "approve"
          ? `租户「${tenantName(saved.tenant_id)}」对产品「${saved.display_name}」的申请已通过：该租户现在可以按订阅调用这个产品。审批人字段存的是管理员密钥的指纹前缀，不是密钥本身。`
          : `租户「${tenantName(saved.tenant_id)}」对产品「${saved.display_name}」的申请已驳回：该租户调用这个产品会在发出请求前被拒；驳回可逆——租户重新提交一次申请就会回到待审批。`,
      );
    } catch (requestError) {
      setMessage(requestError.message || "提交审批结论失败");
    } finally {
      setBusy("");
    }
  }

  const pendingCount = rows.filter((row) => row.status === "pending").length;

  return (
    <section style={PAGE.section}>
      <SectionTitle
        title="订阅审批"
        intro={
          <>
            租户在自己的工作台对某个模型产品提交申请，这里给出全部申请的清单与判定入口。判定只有通过与驳回两种，
            后端不提供审批备注字段，也不允许对已定案的申请改判；本页只用管理员 API Key，管理员密钥不能代租户提交申请。
          </>
        }
      />
      <div style={PAGE.rowBaseline}>
        <label style={{ display: "grid", gap: 4 }}>
          <span style={{ color: TONE.muted }}>按状态筛选</span>
          <select value={status} onChange={(event) => setStatus(event.target.value)}>
            {FILTERS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <button type="button" onClick={load} disabled={Boolean(busy)}>
          刷新申请清单
        </button>
      </div>
      <Hint>
        {status
          ? `当前筛选＝${SUBSCRIPTION_STATUS_LABELS[status] || status}，读到 ${rows.length} 条。`
          : `当前未筛选，读到 ${rows.length} 条。`}
        {status === "" && rows.length > 0 && ` 其中待审批 ${pendingCount} 条。`}
        {rows.length === 0 &&
          " 0 条有两种可能：这个筛选条件下库里确实没有申请行，或列表读取失败——读取失败会在下面显示红色错误行，两者可区分。"}
      </Hint>
      <ErrorLine>{error}</ErrorLine>
      <StatusLine>{message}</StatusLine>
      {rows.length > 0 && (
        <div style={{ display: "grid", gap: 16 }}>
          {rows.map((row) => (
            <article key={row.id} style={PAGE.card}>
              <div style={PAGE.rowBaseline}>
                <strong style={{ wordBreak: "break-all" }}>{row.display_name}</strong>
                <span style={{ color: TONE.muted }}>型号 {row.model_name || "（未标型号）"}</span>
                <span style={{ color: row.category ? TONE.muted : TONE.faint }}>
                  {row.category || "（未分类）"}
                </span>
                <span
                  style={{
                    color:
                      row.status === "approved" ? TONE.ok : row.status === "pending" ? "#b45309" : TONE.danger,
                  }}
                >
                  {SUBSCRIPTION_STATUS_LABELS[row.status] || `未识别的状态值 ${row.status}`}
                </span>
              </div>
              <p style={{ margin: "0 0 8px", color: TONE.muted, fontSize: 13 }}>{priceNote(row)}</p>
              <dl style={PAGE.dl}>
                <dt style={{ color: TONE.muted }}>申请租户</dt>
                <dd style={{ margin: 0, wordBreak: "break-all" }}>
                  {tenantName(row.tenant_id)}（标识 {row.tenant_id}）
                </dd>
                <dt style={{ color: TONE.muted }}>产品标识</dt>
                <dd style={{ margin: 0, wordBreak: "break-all" }}>{row.product_id}</dd>
                <dt style={{ color: TONE.muted }}>申请理由</dt>
                <dd style={{ margin: 0, wordBreak: "break-word" }}>
                  {row.requested_reason || "（租户提交时留空，没有理由文本）"}
                </dd>
                <dt style={{ color: TONE.muted }}>审批人</dt>
                <dd style={{ margin: 0, wordBreak: "break-all" }}>
                  {row.decided_by || "—（还没判定）"}
                  <div style={{ color: TONE.faint, fontSize: 12 }}>{SUBSCRIPTION_FIELD_HINTS.decided_by}</div>
                </dd>
                <dt style={{ color: TONE.muted }}>判定时间</dt>
                <dd style={{ margin: 0, wordBreak: "break-all" }}>
                  {row.decided_at || "—（还没判定）"}
                  {!row.decided_at && (
                    <div style={{ color: TONE.faint, fontSize: 12 }}>
                      待审批的行没有判定时间，只有提交时间。
                    </div>
                  )}
                </dd>
                <dt style={{ color: TONE.muted }}>提交时间</dt>
                <dd style={{ margin: 0, wordBreak: "break-all" }}>
                  {row.created_at || "接口未回该字段"}
                  <div style={{ color: TONE.faint, fontSize: 12 }}>{SUBSCRIPTION_FIELD_HINTS.created_at}</div>
                </dd>
                <dt style={{ color: TONE.muted }}>最后变动时间</dt>
                <dd style={{ margin: 0, wordBreak: "break-all" }}>{row.updated_at || "接口未回该字段"}</dd>
              </dl>
              {row.status === "pending" ? (
                <div style={{ ...PAGE.row, marginTop: 12 }}>
                  <button
                    type="button"
                    onClick={() => decide(row, "approve")}
                    disabled={Boolean(busy) && busy !== `${row.id}:approve`}
                  >
                    通过
                  </button>
                  <button
                    type="button"
                    onClick={() => decide(row, "reject")}
                    disabled={Boolean(busy) && busy !== `${row.id}:reject`}
                  >
                    驳回
                  </button>
                </div>
              ) : (
                <p style={{ color: TONE.muted, fontSize: 13, marginTop: 12, marginBottom: 0 }}>
                  这一条已定案，页面不再提供改判入口。
                  {row.status === "rejected" && " 租户重新提交同一条申请会让它回到待审批状态，届时这里会出现判定按钮。"}
                </p>
              )}
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
