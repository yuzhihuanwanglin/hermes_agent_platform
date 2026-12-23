import { useEffect, useState } from "react";
import { readTenantKey, tenantApi, tenantErrorText } from "../shared/api/tenant.js";
import { ErrorLine, Hint, PAGE, StatusLine, TONE } from "../shared/ui.jsx";

const STATUS_LABELS = {
  pending: "待管理员审批（还没判，调用这个产品会被拒）",
  approved: "已通过（可以调用这个产品，仍受管理员设的用量上限约束）",
  rejected: "已驳回（调用这个产品会在发出请求前被拒；重新提交一次申请可回到待审批）",
};

const STATUS_SHORT = { pending: "待审批", approved: "已通过", rejected: "已驳回" };

export default function Marketplace({ reloadSeq }) {
  const [offerings, setOfferings] = useState([]);
  const [rule, setRule] = useState("");
  const [mine, setMine] = useState([]);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [reasons, setReasons] = useState({});
  const [busy, setBusy] = useState("");

  async function load() {
    try {
      const [offeringResponse, subscriptionResponse] = await Promise.all([
        tenantApi.listOfferings(),
        tenantApi.listSubscriptions(),
      ]);
      if (!offeringResponse.ok) {
        setOfferings([]);
        setRule("");
        setError(await tenantErrorText(offeringResponse, "读取可申请的产品"));
        return;
      }
      if (!subscriptionResponse.ok) {
        setMine([]);
        setError(await tenantErrorText(subscriptionResponse, "读取我的订阅"));
        return;
      }
      const offeringPayload = await offeringResponse.json();
      setOfferings(Array.isArray(offeringPayload.data) ? offeringPayload.data : []);
      setRule(offeringPayload.visibility_rule || "");
      const subscriptionPayload = await subscriptionResponse.json();
      setMine(Array.isArray(subscriptionPayload) ? subscriptionPayload : []);
      setError("");
    } catch (requestError) {
      setOfferings([]);
      setMine([]);
      setError(requestError.message || "读取模型广场失败");
    }
  }

  useEffect(() => {
    load();
  }, [reloadSeq]);

  function subscriptionFor(productId) {
    return mine.find((row) => row.product_id === productId) || null;
  }

  async function apply(product) {
    setMessage("");
    setBusy(product.id);
    try {
      const response = await tenantApi.createSubscription({
        product_id: product.id,
        requested_reason: (reasons[product.id] || "").trim(),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        setMessage(
          `申请没有提交出去：${await tenantErrorText(response, "提交订阅申请")}` +
            (body.detail ? "" : "（后端未回原因文本）"),
        );
        return;
      }
      const saved = await response.json();
      await load();
      setMessage(
        response.status === 201
          ? `已对「${saved.display_name}」提交申请，状态＝${STATUS_SHORT[saved.status]}，等管理员在后台判定。提交一条申请不会立刻放开调用。`
          : `「${saved.display_name}」此前已有申请记录，后端按现状返回，状态＝${STATUS_SHORT[saved.status]}（同「租户 × 产品」只会有一行，重复提交不新建）。` +
            (saved.status === "pending" ? " 若上一次是被驳回，这次提交已把它重开为待审批。" : ""),
      );
    } catch (requestError) {
      setMessage(requestError.message || "提交订阅申请失败");
    } finally {
      setBusy("");
    }
  }

  return (
    <section style={PAGE.section}>
      <h2>模型广场与订阅</h2>
      <p style={{ color: TONE.muted }}>
        这里列出对本租户可见的产品：可见＝产品已启用＋厂商已启用＋发布给全体租户或单独发布给本租户。
        申请只是提交一条待审批记录，通过与否由管理员判定；通过后仍要受管理员为该「租户 × 产品 × 窗口」设的用量上限约束。
        本页只用租户 API Key，租户标识由后端从这把 Key 判定，表单里没有填租户的地方。
      </p>
      <div style={{ ...PAGE.row, marginBottom: 12 }}>
        <button type="button" onClick={load} disabled={Boolean(busy)}>
          刷新产品与我的申请
        </button>
      </div>
      <ErrorLine>{error}</ErrorLine>
      <StatusLine>{message}</StatusLine>
      {!error && (
        <Hint>
          可读产品 {offerings.length} 条，我已提交过申请的 {mine.length} 条。接口给出的可见规则原文：
          {rule || "（未返回）"}。
          {offerings.length === 0 &&
            " 0 条＝本租户当前看不到任何上架产品（没有任何产品同时满足三道上架条件），不代表后端没启动。"}
        </Hint>
      )}
      {offerings.length > 0 && (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fill, minmax(min(100%, 320px), 1fr))",
            gap: 16,
          }}
        >
          {offerings.map((product) => {
            const existing = subscriptionFor(product.id);
            return (
              <article key={product.id} style={PAGE.card}>
                <strong style={{ wordBreak: "break-all" }}>{product.display_name || "（未填展示名）"}</strong>
                <p style={{ color: TONE.muted, fontSize: 13, margin: "4px 0 8px" }}>
                  型号 {product.model_name || "未标注"}｜分类 {product.category || "未分类"}｜
                  {product.published_to === "tenant"
                    ? "单独发布给本租户（不在公开目录里）"
                    : "发布给全体租户"}
                </p>
                <dl style={PAGE.dl}>
                  <dt style={{ color: TONE.muted }}>价格</dt>
                  <dd style={{ margin: 0 }}>
                    {product.priced
                      ? `输入 ${product.input_unit_price}／输出 ${product.output_unit_price} ${product.currency} 最小货币单位，每 ${product.price_unit} 词元`
                      : "未配单价"}
                    <div style={{ color: TONE.faint, fontSize: 12 }}>
                      {product.priced
                        ? "金额为最小货币单位：USD 下 100 个单位＝1 美元。"
                        : "未配单价不等于免费：调用照常计用量，只是用量看板的金额列把它记成未记账。"}
                    </div>
                  </dd>
                  <dt style={{ color: TONE.muted }}>上下文窗口</dt>
                  <dd style={{ margin: 0 }}>
                    {product.context_window ? `${product.context_window} 词元` : "未标注"}
                  </dd>
                  <dt style={{ color: TONE.muted }}>我的申请状态</dt>
                  <dd style={{ margin: 0 }}>
                    {existing ? STATUS_LABELS[existing.status] || existing.status : "尚未提交申请"}
                  </dd>
                </dl>
                <label style={{ ...PAGE.labelBlock, marginTop: 12, marginBottom: 8 }}>
                  申请理由（可留空，最长 1000 字符，管理员在后台会看到原文）
                  <textarea
                    value={reasons[product.id] || ""}
                    onChange={(event) =>
                      setReasons((current) => ({ ...current, [product.id]: event.target.value }))
                    }
                    rows={2}
                    maxLength={1000}
                    placeholder="例如：内部代码评审流水线需要该型号"
                  />
                </label>
                <div style={PAGE.row}>
                  <button type="button" onClick={() => apply(product)} disabled={Boolean(busy)}>
                    {busy === product.id
                      ? "提交中..."
                      : existing?.status === "rejected"
                        ? "重新提交申请"
                        : "提交申请"}
                  </button>
                </div>
                {existing && (
                  <Hint>
                    这条申请建于 {existing.created_at || "（接口未回时间）"}（后端按 UTC 存、不带时区后缀）；
                    {existing.decided_at
                      ? `判定于 ${existing.decided_at}，审批人 ${existing.decided_by || "未记录"}（固定标识，不含密钥派生值；旧行可能是改动前的密钥指纹）。`
                      : "还没有判定。"}
                  </Hint>
                )}
              </article>
            );
          })}
        </div>
      )}
      {mine.length > 0 && (
        <div style={{ marginTop: 20 }}>
          <h3>我提交过的申请</h3>
          <div style={{ display: "grid", gap: 12 }}>
            {mine.map((row) => (
              <article key={row.id} style={PAGE.card}>
                <div style={PAGE.rowBaseline}>
                  <strong>{row.display_name}</strong>
                  <span style={{ color: row.status === "approved" ? TONE.ok : TONE.muted }}>
                    {STATUS_SHORT[row.status] || row.status}
                  </span>
                </div>
                <dl style={PAGE.dl}>
                  <dt style={{ color: TONE.muted }}>含义</dt>
                  <dd style={{ margin: 0 }}>{STATUS_LABELS[row.status] || `未识别的状态值 ${row.status}`}</dd>
                  <dt style={{ color: TONE.muted }}>申请理由</dt>
                  <dd style={{ margin: 0, wordBreak: "break-word" }}>{row.requested_reason || "（提交时留空）"}</dd>
                  <dt style={{ color: TONE.muted }}>提交时间</dt>
                  <dd style={{ margin: 0, wordBreak: "break-all" }}>{row.created_at || "接口未回该字段"}</dd>
                  <dt style={{ color: TONE.muted }}>判定时间</dt>
                  <dd style={{ margin: 0, wordBreak: "break-all" }}>{row.decided_at || "—（还没判定）"}</dd>
                </dl>
              </article>
            ))}
          </div>
          <p style={{ color: TONE.muted, fontSize: 13, marginTop: 12 }}>
            申请一旦被驳回，重新提交同一产品会把那一行重开为待审批并覆盖理由；已通过的行不会被重复提交改动，也不在这里提供撤销入口。
          </p>
        </div>
      )}
    </section>
  );
}
