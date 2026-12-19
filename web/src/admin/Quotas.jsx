import { useEffect, useState } from "react";
import { adminApi, adminErrorText } from "../shared/api/admin.js";
import { QUOTA_FIELD_HINTS, USAGE_PERIOD_LABELS } from "./labels.js";
import { ErrorLine, Hint, PAGE, SectionTitle, StatusLine, TONE } from "../shared/ui.jsx";

const DIMENSIONS = [
  ["max_requests", "请求数上限"],
  ["max_total_tokens", "词元上限"],
  ["max_cost_minor_units", "金额上限"],
];

function ceilingText(value, unit) {
  if (value === null || value === undefined) return "不限（null）";
  return `${value} ${unit}`;
}

function formFromRow(row) {
  return {
    tenant_id: row.tenant_id,
    product_id: row.product_id,
    period: row.period,
    max_requests: row.max_requests ?? "",
    max_total_tokens: row.max_total_tokens ?? "",
    max_cost_minor_units: row.max_cost_minor_units ?? "",
  };
}

function parseCeiling(raw) {
  if (raw === "") return { state: "ok", value: null };
  const num = Number(raw);
  if (!Number.isInteger(num) || num < 0) return { state: "bad", value: raw };
  return { state: "ok", value: num };
}

export default function Quotas({ reloadSeq, onMutated }) {
  const [rows, setRows] = useState([]);
  const [products, setProducts] = useState([]);
  const [tenants, setTenants] = useState([]);
  const [filterTenant, setFilterTenant] = useState("");
  const [filterProduct, setFilterProduct] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [form, setForm] = useState(null);
  const [saving, setSaving] = useState(false);
  const [confirmKey, setConfirmKey] = useState("");

  async function load() {
    try {
      const response = await adminApi.listQuotas({ tenantId: filterTenant, productId: filterProduct });
      if (!response.ok) {
        setRows([]);
        setError(await adminErrorText(response, "读取配额上限"));
        return;
      }
      const data = await response.json();
      setRows(Array.isArray(data) ? data : []);
      setError("");
    } catch (requestError) {
      setRows([]);
      setError(requestError.message || "读取配额上限失败");
    }
  }

  async function loadOptions() {
    try {
      const [productResponse, tenantResponse] = await Promise.all([
        adminApi.listModelProducts(),
        adminApi.listTenants(),
      ]);
      const productData = productResponse.ok ? await productResponse.json() : [];
      const tenantData = tenantResponse.ok ? await tenantResponse.json() : [];
      setProducts(Array.isArray(productData) ? productData : []);
      setTenants(Array.isArray(tenantData) ? tenantData : []);
    } catch (requestError) {
      setProducts([]);
      setTenants([]);
    }
  }

  useEffect(() => {
    load();
  }, [reloadSeq, filterTenant, filterProduct]);

  useEffect(() => {
    loadOptions();
  }, [reloadSeq]);

  function tenantName(id) {
    const hit = tenants.find((item) => item.id === id);
    return hit ? hit.name : "（该租户不在租户列表里，可能已删除）";
  }

  function productLabel(id) {
    const hit = products.find((item) => item.id === id);
    return hit ? `${hit.display_name}（${hit.model_name || hit.provider_id}）` : id;
  }

  function openCreate() {
    setMessage("");
    setConfirmKey("");
    setForm({ tenant_id: "", product_id: "", period: "day", max_requests: "", max_total_tokens: "", max_cost_minor_units: "" });
  }

  function setField(field, value) {
    setForm((current) => ({ ...current, [field]: value }));
  }

  async function submitForm(event) {
    event.preventDefault();
    if (!form) return;
    setMessage("");
    if (!form.tenant_id || !form.product_id) {
      setMessage("请先选租户和产品。此请求未发送，后端不会被改动。");
      return;
    }
    const payload = { tenant_id: form.tenant_id, product_id: form.product_id, period: form.period };
    for (const [key, label] of DIMENSIONS) {
      const parsed = parseCeiling(form[key]);
      if (parsed.state === "bad") {
        setMessage(`「${label}」需要是不小于 0 的整数，或留空表示不限。当前填的是「${parsed.value}」。此请求未发送。`);
        return;
      }
      payload[key] = parsed.value;
    }
    if (DIMENSIONS.every(([key]) => payload[key] === null)) {
      setMessage(
        "三个上限全部留空＝这一行什么都不拦，后端会直接返回 422。要放开一个窗口请用「撤销这一行」把它删掉；此请求未发送。",
      );
      return;
    }
    setSaving(true);
    try {
      const response = await adminApi.saveQuota(payload);
      if (!response.ok) {
        setMessage(await adminErrorText(response, "保存配额上限"));
        return;
      }
      const saved = await response.json();
      const created = response.status === 201;
      await load();
      onMutated?.();
      setForm(null);
      const capped = DIMENSIONS.filter(([key]) => payload[key] !== null)
        .map(([key, label]) => `${label} ${payload[key]}`)
        .join("、");
      setMessage(
        created
          ? `已新建一行：租户「${tenantName(saved.tenant_id)}」× 产品「${saved.display_name}」× ${USAGE_PERIOD_LABELS[saved.period]}，拦住 ${capped}。`
          : `已改写这一行：租户「${tenantName(saved.tenant_id)}」× 产品「${saved.display_name}」× ${USAGE_PERIOD_LABELS[saved.period]}，现在拦住 ${capped}；未填的维度已改回不限。`,
      );
    } catch (requestError) {
      setMessage(requestError.message || "保存配额上限失败");
    } finally {
      setSaving(false);
    }
  }

  async function remove(row) {
    setMessage("");
    if (confirmKey !== row.id) {
      setConfirmKey(row.id);
      return;
    }
    setSaving(true);
    try {
      const response = await adminApi.removeQuota({
        tenantId: row.tenant_id,
        productId: row.product_id,
        period: row.period,
      });
      if (response.status === 404) {
        const body = await response.json().catch(() => ({}));
        setMessage(`这一行已经不在库里了（后端 404），没有撤销任何东西。后端原文：${body.detail || ""}`);
        await load();
        return;
      }
      if (!response.ok) {
        setMessage(await adminErrorText(response, "撤销配额上限"));
        return;
      }
      setConfirmKey("");
      await load();
      onMutated?.();
      setMessage(
        `已撤销租户「${tenantName(row.tenant_id)}」对产品「${row.display_name}」的 ${USAGE_PERIOD_LABELS[row.period]}上限：这个窗口重新敞开，该租户在这个窗口内的调用不再按词元、请求数或金额拦。订阅本身仍然有效。`,
      );
    } catch (requestError) {
      setMessage(requestError.message || "撤销配额上限失败");
    } finally {
      setSaving(false);
    }
  }

  const productCurrency = (id) => products.find((item) => item.id === id)?.currency || "（未取到币种）";

  return (
    <section style={PAGE.section}>
      <SectionTitle
        title="配额上限"
        intro={
          <>
            一行＝一个「租户 × 产品 × 统计窗口」的天花板，三个维度各自独立：请求数、词元数、金额。
            留空与 0 是两种答案——留空表示这一维不限，0 表示这个窗口一点都不给，会把该租户对该产品的调用全部拒掉。
            上限只在订阅已通过后才会被判定；一行都没配＝该窗口不拦，不等于拦 0。
          </>
        }
      />
      <div style={PAGE.rowBaseline}>
        <label style={{ display: "grid", gap: 4 }}>
          <span style={{ color: TONE.muted }}>只看某个租户</span>
          <select value={filterTenant} onChange={(event) => setFilterTenant(event.target.value)}>
            <option value="">全部租户</option>
            {tenants.map((tenant) => (
              <option key={tenant.id} value={tenant.id}>
                {tenant.name}
              </option>
            ))}
          </select>
        </label>
        <label style={{ display: "grid", gap: 4 }}>
          <span style={{ color: TONE.muted }}>只看某个产品</span>
          <select value={filterProduct} onChange={(event) => setFilterProduct(event.target.value)}>
            <option value="">全部产品</option>
            {products.map((product) => (
              <option key={product.id} value={product.id}>
                {product.display_name}
              </option>
            ))}
          </select>
        </label>
        <button type="button" onClick={load} disabled={saving}>
          刷新上限清单
        </button>
        <button type="button" onClick={openCreate} disabled={saving}>
          新增／改写一行上限
        </button>
      </div>
      <Hint>
        当前读到 {rows.length} 行上限。
        {rows.length === 0 &&
          " 0 行＝这个筛选条件下 quota_policies 里没有行，对应的窗口一律不拦；这不代表配额功能关闭，也不代表调用会被拒。"}
      </Hint>
      <ErrorLine>{error}</ErrorLine>
      <StatusLine>{message}</StatusLine>
      {products.length === 0 && !error && (
        <p style={{ color: TONE.danger }}>
          产品下拉读到 0 项：/v1/admin/model-products 没有返回任何行，现在没有任何产品可配上限，也没有已上架的模型可审批。
          先到模型厂商一节确认厂商已启用，再经广场商品接口建产品。
        </p>
      )}
      {rows.length > 0 && (
        <div style={{ display: "grid", gap: 16 }}>
          {rows.map((row) => (
            <article key={row.id} style={PAGE.card}>
              <div style={PAGE.rowBaseline}>
                <strong>{productLabel(row.product_id)}</strong>
                <span style={{ color: TONE.muted }}>{USAGE_PERIOD_LABELS[row.period] || row.period}</span>
              </div>
              <p style={{ margin: "0 0 8px", color: TONE.muted, fontSize: 13 }}>
                租户：{tenantName(row.tenant_id)}（标识 {row.tenant_id}）
              </p>
              <dl style={PAGE.dl}>
                <dt style={{ color: TONE.muted }}>请求数</dt>
                <dd style={{ margin: 0 }}>{ceilingText(row.max_requests, "次调用")}</dd>
                <dt style={{ color: TONE.muted }}>词元数</dt>
                <dd style={{ margin: 0 }}>{ceilingText(row.max_total_tokens, "个词元")}</dd>
                <dt style={{ color: TONE.muted }}>金额</dt>
                <dd style={{ margin: 0 }}>
                  {row.max_cost_minor_units === null
                    ? "不限（null）"
                    : `${row.max_cost_minor_units} ${row.currency || productCurrency(row.product_id)} 最小货币单位`}
                  <div style={{ color: TONE.faint, fontSize: 12 }}>{QUOTA_FIELD_HINTS.max_cost_minor_units}</div>
                </dd>
                <dt style={{ color: TONE.muted }}>最后变动时间</dt>
                <dd style={{ margin: 0, wordBreak: "break-all" }}>{row.updated_at || "接口未回该字段"}</dd>
              </dl>
              <div style={{ ...PAGE.row, marginTop: 12 }}>
                <button type="button" onClick={() => setForm(formFromRow(row))} disabled={saving}>
                  按这一行改
                </button>
                {confirmKey === row.id ? (
                  <>
                    <button type="button" onClick={() => remove(row)} disabled={saving}>
                      确认撤销这一行
                    </button>
                    <button type="button" onClick={() => setConfirmKey("")} disabled={saving}>
                      取消
                    </button>
                  </>
                ) : (
                  <button type="button" onClick={() => remove(row)} disabled={saving}>
                    撤销这一行
                  </button>
                )}
              </div>
              {confirmKey === row.id && (
                <p style={{ color: TONE.danger, fontSize: 13, margin: "8px 0 0" }}>
                  再点一次「确认撤销这一行」会真的删掉 quota_policies 里的这条上限：该租户对该产品在这个窗口内不再受任何维度约束。
                  订阅关系与历史账行都不受影响。此操作不可逆，要恢复得重新填一行。
                </p>
              )}
            </article>
          ))}
        </div>
      )}
      {form && (
        <form
          onSubmit={submitForm}
          style={{ marginTop: 16, borderTop: "1px solid #e5e7eb", paddingTop: 16 }}
        >
          <h3>新增／改写一行上限</h3>
          <p style={{ color: TONE.muted, fontSize: 13 }}>
            同一「租户 × 产品 × 窗口」只有一行：选到已有组合就是改它，整行覆盖提交——本表单没填的维度会被写成不限，
            而不是保留原值。要保留原值请用列表里的「按这一行改」，它会把当前读数填进来。
          </p>
          <label style={PAGE.labelBlock}>
            租户
            <select value={form.tenant_id} onChange={(event) => setField("tenant_id", event.target.value)} required>
              <option value="">请选择租户</option>
              {tenants.map((tenant) => (
                <option key={tenant.id} value={tenant.id}>
                  {tenant.name}（{tenant.id}）
                </option>
              ))}
            </select>
            <small style={{ color: TONE.muted }}>{QUOTA_FIELD_HINTS.tenant_id}</small>
          </label>
          <label style={PAGE.labelBlock}>
            产品
            <select
              value={form.product_id}
              onChange={(event) => setField("product_id", event.target.value)}
              required
            >
              <option value="">请选择产品</option>
              {products.map((product) => (
                <option key={product.id} value={product.id}>
                  {product.display_name}（{product.model_name || product.provider_id}）
                  {product.enabled ? "" : " · 已停用"}
                </option>
              ))}
            </select>
            <small style={{ color: TONE.muted }}>{QUOTA_FIELD_HINTS.product_id}</small>
          </label>
          <label style={PAGE.labelBlock}>
            统计窗口
            <select value={form.period} onChange={(event) => setField("period", event.target.value)}>
              {Object.entries(USAGE_PERIOD_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
            <small style={{ color: TONE.muted }}>{QUOTA_FIELD_HINTS.period}</small>
          </label>
          {DIMENSIONS.map(([key, label]) => (
            <label key={key} style={PAGE.labelBlock}>
              {label}
              <input
                type="number"
                min={0}
                step={1}
                value={form[key]}
                onChange={(event) => setField(key, event.target.value)}
                placeholder="留空＝这一维不限"
              />
              <small style={{ color: TONE.muted }}>{QUOTA_FIELD_HINTS[key]}</small>
            </label>
          ))}
          {form.product_id && (
            <p style={{ color: TONE.muted, fontSize: 13 }}>
              金额上限按产品币种 {productCurrency(form.product_id)} 的最小货币单位计。
            </p>
          )}
          <div style={PAGE.row}>
            <button type="submit" disabled={saving}>
              {saving ? "提交中..." : "提交这一行"}
            </button>
            <button type="button" onClick={() => setForm(null)} disabled={saving}>
              取消（关闭表单，不发送请求）
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
