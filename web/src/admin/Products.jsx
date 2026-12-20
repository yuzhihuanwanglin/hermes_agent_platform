import { useEffect, useState } from "react";
import { adminApi, adminErrorText } from "../shared/api/admin.js";
import { Hint, PAGE, SectionTitle, StatusLine, TONE, ErrorLine } from "../shared/ui.jsx";

const BLANK_FORM = {
  mode: "create",
  id: "",
  provider_id: "",
  model_ref: "",
  display_name: "",
  summary: "",
  category: "",
  context_window: "",
  input_unit_price: "",
  output_unit_price: "",
  currency: "USD",
  price_unit: "1000000",
  enabled: true,
  clear_input_price: false,
  clear_output_price: false,
};

const AUDIENCE_LABELS = {
  all_tenants: "发布给全体租户（进公开目录，任何访客在 /marketplace/ 都看得见）",
  tenant: "单独发布给某个租户（不进公开目录，只有该租户在自己的工作台看得见）",
};

function intOrNull(raw, { label, min, allowEmpty = true }) {
  if (raw === "") {
    if (!allowEmpty) return { state: "bad", text: `「${label}」不能留空。` };
    return { state: "ok", value: null };
  }
  const num = Number(raw);
  if (!Number.isInteger(num) || (min !== undefined && num < min)) {
    return { state: "bad", text: `「${label}」需要是不小于 ${min} 的整数，当前填的是「${raw}」。` };
  }
  return { state: "ok", value: num };
}

function validate(form) {
  if (!form.provider_id) return "没选厂商：POST 会被后端 422 拒掉，这条请求未在页面发出。";
  if (!form.model_ref.trim()) return "没填型号标识：一个产品必须指向某个厂商下的一个型号。";
  if (form.display_name.trim().length < 1) return "展示名不能为空：广场卡片与订阅清单都按它显示。";
  if (form.display_name.length > 200) return "展示名超过 200 字符上限，后端会 422。";
  if (form.summary.length > 2000) return "简介超过 2000 字符上限，后端会 422。";
  if (form.category.length > 60) return "分类超过 60 字符上限，后端会 422。";
  if (!/^[A-Z]{3}$/.test(form.currency.trim().toUpperCase())) {
    return `币种「${form.currency}」不是 3 位大写字母（例如 USD、CNY），后端会 422。`;
  }
  const windowCheck = intOrNull(form.context_window, { label: "上下文窗口", min: 1 });
  if (windowCheck.state === "bad") return windowCheck.text;
  const stepCheck = intOrNull(form.price_unit, { label: "计价步长", min: 1, allowEmpty: false });
  if (stepCheck.state === "bad") return stepCheck.text;
  for (const [key, label] of [
    ["input_unit_price", "输入单价"],
    ["output_unit_price", "输出单价"],
  ]) {
    if (form[key] === "" && form.mode === "edit" && form[`clear_${key}`]) continue;
    const check = intOrNull(form[key], { label, min: 0 });
    if (check.state === "bad") return check.text;
  }
  return "";
}

export default function Products({ reloadSeq, tenants, onMutated }) {
  const [rows, setRows] = useState([]);
  const [providers, setProviders] = useState([]);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [form, setForm] = useState(null);
  const [saving, setSaving] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState("");
  const [pubFor, setPubFor] = useState("");
  const [pubAll, setPubAll] = useState(false);
  const [pubTenants, setPubTenants] = useState([]);
  const [pubBusy, setPubBusy] = useState(false);

  async function load() {
    try {
      const response = await adminApi.listModelProducts();
      if (!response.ok) {
        setRows([]);
        setError(await adminErrorText(response, "读取模型产品清单"));
        return;
      }
      const data = await response.json();
      setRows(Array.isArray(data) ? data : []);
      setError("");
    } catch (requestError) {
      setRows([]);
      setError(requestError.message || "读取模型产品清单失败");
    }
  }

  async function loadProviders() {
    try {
      const response = await adminApi.listModelProviders();
      const data = response.ok ? await response.json() : [];
      setProviders(Array.isArray(data) ? data : []);
    } catch (requestError) {
      setProviders([]);
    }
  }

  useEffect(() => {
    load();
  }, [reloadSeq]);

  useEffect(() => {
    loadProviders();
  }, [reloadSeq]);

  async function refreshRow(row) {
    setMessage("");
    try {
      const response = await adminApi.getModelProduct(row.id);
      if (!response.ok) {
        setMessage(await adminErrorText(response, `单读产品 ${row.id}`));
        return;
      }
      const fresh = await response.json();
      setRows((current) => current.map((item) => (item.id === fresh.id ? fresh : item)));
      const pubs = Array.isArray(fresh.publications) ? fresh.publications : [];
      setMessage(
        `单读产品 ${fresh.id} 完成：展示名「${fresh.display_name}」，发布对象 ${pubs.length} 条` +
          (pubs.length === 0 ? "（当前谁都看不到它）" : "") +
          "。这一格用的是 GET /v1/admin/model-products/{产品标识}，与上方清单的整表读取是两个接口。",
      );
    } catch (requestError) {
      setMessage(requestError.message || "单读产品失败");
    }
  }

  function openCreate() {
    setMessage("");
    setForm({ ...BLANK_FORM });
  }

  function openEdit(row) {
    setMessage("");
    setForm({
      ...BLANK_FORM,
      mode: "edit",
      id: row.id,
      provider_id: row.provider_id,
      model_ref: row.model_name || row.model_ref,
      display_name: row.display_name || "",
      summary: row.summary || "",
      category: row.category || "",
      context_window: row.context_window ?? "",
      input_unit_price: row.input_unit_price ?? "",
      output_unit_price: row.output_unit_price ?? "",
      currency: row.currency || "USD",
      price_unit: String(row.price_unit ?? 1000000),
      enabled: Boolean(row.enabled),
    });
  }

  function setField(field, value) {
    setForm((current) => ({ ...current, [field]: value }));
  }

  function payloadFrom(form) {
    const shared = {
      display_name: form.display_name.trim(),
      summary: form.summary.trim(),
      category: form.category.trim(),
      context_window: form.context_window === "" ? null : Number(form.context_window),
      currency: form.currency.trim().toUpperCase(),
      price_unit: Number(form.price_unit),
      enabled: form.enabled,
    };
    return shared;
  }

  async function submit(event) {
    event.preventDefault();
    if (!form) return;
    const invalid = validate(form);
    if (invalid) {
      setMessage(`未发送：${invalid}`);
      return;
    }
    setSaving(true);
    setMessage("");
    try {
      let response;
      if (form.mode === "create") {
        response = await adminApi.createModelProduct({
          provider_id: form.provider_id,
          model_ref: form.model_ref.trim(),
          ...payloadFrom(form),
          input_unit_price: form.input_unit_price === "" ? null : Number(form.input_unit_price),
          output_unit_price: form.output_unit_price === "" ? null : Number(form.output_unit_price),
        });
      } else {
        const body = payloadFrom(form);
        if (form.input_unit_price === "" && !form.clear_input_price) delete body.input_unit_price;
        else body.input_unit_price = form.input_unit_price === "" ? null : Number(form.input_unit_price);
        if (form.clear_input_price) body.clear_input_price = true;
        if (form.output_unit_price === "" && !form.clear_output_price) delete body.output_unit_price;
        else body.output_unit_price = form.output_unit_price === "" ? null : Number(form.output_unit_price);
        if (form.clear_output_price) body.clear_output_price = true;
        response = await adminApi.updateModelProduct(form.id, body);
      }
      if (!response.ok) {
        setMessage(await adminErrorText(response, form.mode === "create" ? "新建模型产品" : "改写模型产品"));
        return;
      }
      const saved = await response.json();
      await load();
      onMutated?.();
      setMessage(
        response.status === 201
          ? `已新建产品「${saved.display_name}」（标识 ${saved.id}，指向 ${saved.model_ref}）。` +
            "新建只是登记，还没有发布：要在广场和租户工作台出现，得在下面设发布对象。"
          : `已改写产品「${saved.display_name}」：厂商与型号标识不可改（改了会让已有发布与价格指向另一个型号），` +
            "其余字段按本次表单整列覆盖，勾了「清为未定价」的那一维已置空。",
      );
      setForm(null);
    } catch (requestError) {
      setMessage(requestError.message || "提交模型产品失败");
    } finally {
      setSaving(false);
    }
  }

  async function remove(row) {
    setMessage("");
    if (confirmDelete !== row.id) {
      setConfirmDelete(row.id);
      return;
    }
    setSaving(true);
    try {
      const response = await adminApi.deleteModelProduct(row.id);
      if (!response.ok) {
        setMessage(await adminErrorText(response, "删除模型产品"));
        return;
      }
      await load();
      onMutated?.();
      setConfirmDelete("");
      setMessage(
        `已删除产品「${row.display_name}」（标识 ${row.id}）：它的发布对象行一并删掉。` +
          "已提交的订阅申请与历史用量账行不受影响，仍留在库里指向那个已不存在的标识。",
      );
    } catch (requestError) {
      setMessage(requestError.message || "删除模型产品失败");
    } finally {
      setSaving(false);
    }
  }

  function openPublication(row) {
    setPubFor(row.id);
    setPubBusy(false);
    const targets = Array.isArray(row.publications) ? row.publications : [];
    setPubAll(targets.some((t) => t.audience === "all_tenants"));
    setPubTenants(targets.filter((t) => t.audience === "tenant" && t.tenant_id).map((t) => t.tenant_id));
    setMessage("");
  }

  async function reloadPublication(row) {
    setPubBusy(true);
    try {
      const response = await adminApi.listPublications(row.id);
      if (!response.ok) {
        setMessage(await adminErrorText(response, "读取发布对象"));
        return;
      }
      const data = await response.json();
      const list = Array.isArray(data) ? data : [];
      setPubAll(list.some((t) => t.audience === "all_tenants"));
      setPubTenants(list.filter((t) => t.audience === "tenant" && t.tenant_id).map((t) => t.tenant_id));
      setMessage(`重新读到 ${list.length} 条发布对象（这是接口直读的结果，可能与上方卡片里的快照不同）。`);
    } catch (requestError) {
      setMessage(requestError.message || "读取发布对象失败");
    } finally {
      setPubBusy(false);
    }
  }

  async function savePublications(row) {
    setPubBusy(true);
    try {
      const targets = [];
      if (pubAll) targets.push({ audience: "all_tenants" });
      for (const tenantId of pubTenants) targets.push({ audience: "tenant", tenant_id: tenantId });
      const response = await adminApi.replacePublications(row.id, targets);
      if (!response.ok) {
        setMessage(await adminErrorText(response, "保存发布对象"));
        return;
      }
      const saved = await response.json();
      await load();
      onMutated?.();
      setMessage(
        saved.length === 0
          ? `已把「${row.display_name}」的发布对象清空：这个产品不再出现在任何清单里（产品行仍在，随时可重新发布）。`
          : `已把「${row.display_name}」的发布对象整列替换为 ${saved.length} 条：` +
            saved.map((t) => (t.audience === "all_tenants" ? "全体租户" : `租户 ${t.tenant_id}`)).join("、") +
            "。这是整列覆盖，不在名单里的旧对象已删除。",
      );
    } catch (requestError) {
      setMessage(requestError.message || "保存发布对象失败");
    } finally {
      setPubBusy(false);
    }
  }

  const providerModels = (id) => providers.find((item) => item.id === id)?.models || [];
  const providerName = (id) => {
    const hit = providers.find((item) => item.id === id);
    return hit ? hit.name || hit.id : id || "（未选厂商）";
  };

  return (
    <section style={PAGE.section}>
      <SectionTitle
        title="模型产品与发布"
        intro={
          <>
            一个产品＝「某个厂商下的某个型号」加上展示名与价格，是广场和订阅审批的操作对象。
            上架要同时满足三件事：产品启用＋厂商启用＋至少一条发布对象；缺任何一条，租户侧与公开目录都读不到它。
            产品标识（厂商与型号）建好之后不可改——要换型号就新建一个产品，把旧的停用或删掉。
          </>
        }
      />
      <div style={PAGE.rowBaseline}>
        <button type="button" onClick={load} disabled={saving}>
          刷新产品清单
        </button>
        <button type="button" onClick={openCreate} disabled={saving}>
          登记新产品
        </button>
      </div>
      <Hint>
        当前读到 {rows.length} 个产品，厂商清单读到 {providers.length} 行。
        {rows.length === 0 &&
          " 0 个＝model_products 表里没有行，广场目录必然为空、租户也无法提交订阅申请；这不代表后端没启动。"}
      </Hint>
      <ErrorLine>{error}</ErrorLine>
      <StatusLine>{message}</StatusLine>
      {rows.length > 0 && (
        <div style={{ display: "grid", gap: 16 }}>
          {rows.map((row) => (
            <article key={row.id} style={PAGE.card}>
              <div style={PAGE.rowBaseline}>
                <strong style={{ wordBreak: "break-all" }}>{row.display_name || "（未填展示名）"}</strong>
                <span style={{ color: TONE.muted }}>型号 {row.model_name || row.model_ref}</span>
                <span style={{ color: TONE.muted }}>厂商 {row.provider_id}</span>
                <span style={{ color: row.enabled ? TONE.ok : TONE.danger }}>
                  {row.enabled ? "产品已启用" : "产品已停用（即使已发布也不出现在清单里）"}
                </span>
                <span style={{ color: row.priced ? TONE.muted : TONE.faint }}>
                  {row.priced ? `已配单价（${row.currency}）` : "未配单价（用量照常记，金额列记为未记账）"}
                </span>
              </div>
              <p style={{ margin: "4px 0 8px", color: TONE.muted, fontSize: 13, wordBreak: "break-all" }}>
                产品标识 {row.id}｜指向 {row.model_ref}｜发布对象{" "}
                {(row.publications || []).length === 0
                  ? "0 条（谁都看不到它）"
                  : (row.publications || [])
                      .map((t) => (t.audience === "all_tenants" ? "全体租户" : `租户 ${t.tenant_id}`))
                      .join("、")}
              </p>
              {row.summary && <p style={{ margin: "0 0 8px", fontSize: 14 }}>{row.summary}</p>}
              <div style={PAGE.row}>
                <button type="button" onClick={() => openEdit(row)} disabled={saving}>
                  改这一行
                </button>
                <button type="button" onClick={() => refreshRow(row)} disabled={saving}>
                  只重读这一行（单个产品接口直读）
                </button>
                <button type="button" onClick={() => openPublication(row)} disabled={saving || pubBusy}>
                  {pubFor === row.id ? "看／改发布对象" : "设发布对象"}
                </button>
                {confirmDelete === row.id ? (
                  <>
                    <button type="button" onClick={() => remove(row)} disabled={saving}>
                      确认删除这个产品
                    </button>
                    <button type="button" onClick={() => setConfirmDelete("")} disabled={saving}>
                      取消
                    </button>
                  </>
                ) : (
                  <button type="button" onClick={() => remove(row)} disabled={saving}>
                    删除这个产品
                  </button>
                )}
              </div>
              {confirmDelete === row.id && (
                <p style={{ color: TONE.danger, fontSize: 13, margin: "8px 0 0" }}>
                  再点一次「确认删除这个产品」会真的删掉 model_products 里的这一行，并连带删掉它的发布对象行。
                  已提交的订阅申请与历史用量账不会删，但它们会指向一个已不存在的产品；此操作不可逆。
                </p>
              )}
              {pubFor === row.id && (
                <div style={{ marginTop: 12, borderTop: "1px dashed var(--line-soft)", paddingTop: 12 }}>
                  <p style={{ color: TONE.muted, fontSize: 13, marginTop: 0 }}>
                    保存＝PUT 整列替换这个产品的发布对象，不是追加；下面没勾中的旧对象会被删掉。
                  </p>
                  <label style={{ display: "block", marginBottom: 8 }}>
                    <input
                      type="checkbox"
                      checked={pubAll}
                      onChange={(event) => setPubAll(event.target.checked)}
                      disabled={pubBusy}
                    />{" "}
                    {AUDIENCE_LABELS.all_tenants}
                  </label>
                  <div style={{ fontSize: 13, color: TONE.muted, marginBottom: 4 }}>
                    {AUDIENCE_LABELS.tenant}——从下面的租户清单里勾选（{tenants.length} 个可选）：
                  </div>
                  <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", gap: 4 }}>
                    {tenants.map((tenant) => (
                      <label key={tenant.id} style={{ fontSize: 13 }}>
                        <input
                          type="checkbox"
                          checked={pubTenants.includes(tenant.id)}
                          disabled={pubBusy}
                          onChange={(event) =>
                            setPubTenants((current) =>
                              event.target.checked
                                ? [...current, tenant.id]
                                : current.filter((item) => item !== tenant.id),
                            )
                          }
                        />{" "}
                        {tenant.name}
                        {!tenant.enabled ? "（已停用）" : ""}
                      </label>
                    ))}
                  </div>
                  <div style={{ ...PAGE.row, marginTop: 10 }}>
                    <button type="button" onClick={() => savePublications(row)} disabled={pubBusy}>
                      {pubBusy ? "处理中..." : "按上面的勾选保存"}
                    </button>
                    <button type="button" onClick={() => reloadPublication(row)} disabled={pubBusy}>
                      只重新读取发布对象（不改）
                    </button>
                    <button type="button" onClick={() => setPubFor("")} disabled={pubBusy}>
                      收起
                    </button>
                  </div>
                </div>
              )}
            </article>
          ))}
        </div>
      )}
      {form && (
        <form onSubmit={submit} style={{ marginTop: 16, borderTop: "1px solid var(--line-soft)", paddingTop: 16 }}>
          <h3>{form.mode === "create" ? "登记新产品" : `改写产品 ${form.id}`}</h3>
          {form.mode === "create" ? (
            <>
              <label style={PAGE.labelBlock}>
                厂商（决定这个产品的型号来自哪一家，只能选清单里已启用的）
                <select value={form.provider_id} onChange={(event) => setField("provider_id", event.target.value)}>
                  <option value="">请选择厂商</option>
                  {providers.map((provider) => (
                    <option key={provider.id} value={provider.id}>
                      {provider.name || provider.id}（{provider.id}）
                      {provider.enabled ? "" : " · 已停用"}
                    </option>
                  ))}
                </select>
              </label>
              <label style={PAGE.labelBlock}>
                型号标识（该厂商声明过的型号名；不在声明列表里会被后端 422 拒掉）
                <input
                  value={form.model_ref}
                  onChange={(event) => setField("model_ref", event.target.value)}
                  list="provider-model-options"
                  placeholder="例如 gpt-4o-mini"
                />
                <datalist id="provider-model-options">
                  {providerModels(form.provider_id).map((model) => (
                    <option key={model} value={model} />
                  ))}
                </datalist>
                {form.provider_id && providerModels(form.provider_id).length > 0 && (
                  <small style={{ color: TONE.muted }}>
                    厂商「{providerName(form.provider_id)}」当前声明的型号：
                    {providerModels(form.provider_id).join("、")}
                  </small>
                )}
              </label>
            </>
          ) : (
            <p style={{ color: TONE.muted, fontSize: 13 }}>
              厂商 {form.provider_id}／型号 {form.model_ref} 固定不可改：后端只允许改展示信息与价格，
              换型号请新建一个产品再停用这一行。
            </p>
          )}
          <label style={PAGE.labelBlock}>
            展示名（广场卡片、订阅清单、用量看板都显示这个）
            <input
              value={form.display_name}
              onChange={(event) => setField("display_name", event.target.value)}
              maxLength={200}
              placeholder="例如 通义千问对话版"
            />
          </label>
          <label style={PAGE.labelBlock}>
            简介（可留空，最长 2000 字符；公开目录页原样显示）
            <textarea
              value={form.summary}
              onChange={(event) => setField("summary", event.target.value)}
              rows={2}
              maxLength={2000}
            />
          </label>
          <label style={PAGE.labelBlock}>
            分类（可留空，最长 60 字符；用于清单分组，留空显示为「未分类」）
            <input value={form.category} onChange={(event) => setField("category", event.target.value)} maxLength={60} />
          </label>
          <label style={PAGE.labelBlock}>
            上下文窗口（该型号单次请求可容纳的最大词元数，含输入与输出；
            {form.mode === "create" ? "留空＝未标注" : "留空＝保持原值不变，接口不支持把它清回未标注"}）
            <input
              type="number"
              min={1}
              step={1}
              value={form.context_window}
              onChange={(event) => setField("context_window", event.target.value)}
            />
          </label>
          <label style={PAGE.labelBlock}>
            输入单价（每个计价步长的最小货币单位数；留空＝未定价，填 0＝这一方向不计费）
            <input
              type="number"
              min={0}
              step={1}
              value={form.input_unit_price}
              onChange={(event) => setField("input_unit_price", event.target.value)}
            />
            {form.mode === "edit" && (
              <small style={{ display: "block", color: TONE.muted }}>
                <label>
                  <input
                    type="checkbox"
                    checked={form.clear_input_price}
                    onChange={(event) => setField("clear_input_price", event.target.checked)}
                  />{" "}
                  把输入单价清为未定价（不勾且留空＝保留原值不动）
                </label>
              </small>
            )}
          </label>
          <label style={PAGE.labelBlock}>
            输出单价（口径同上，按输出词元计）
            <input
              type="number"
              min={0}
              step={1}
              value={form.output_unit_price}
              onChange={(event) => setField("output_unit_price", event.target.value)}
            />
            {form.mode === "edit" && (
              <small style={{ display: "block", color: TONE.muted }}>
                <label>
                  <input
                    type="checkbox"
                    checked={form.clear_output_price}
                    onChange={(event) => setField("clear_output_price", event.target.checked)}
                  />{" "}
                  把输出单价清为未定价（不勾且留空＝保留原值不动）
                </label>
              </small>
            )}
          </label>
          <label style={PAGE.labelBlock}>
            币种（3 位大写字母，例如 USD／CNY；决定上面两个单价和用量看板金额列的单位口径）
            <input
              value={form.currency}
              onChange={(event) => setField("currency", event.target.value)}
              maxLength={3}
              placeholder="USD"
            />
          </label>
          <label style={PAGE.labelBlock}>
            计价步长（多少词元按上面那个单价收一次，例如 1000000＝每百万词元一个价）
            <input
              type="number"
              min={1}
              step={1}
              value={form.price_unit}
              onChange={(event) => setField("price_unit", event.target.value)}
            />
          </label>
          <label style={{ display: "block", marginBottom: 12 }}>
            <input
              type="checkbox"
              checked={form.enabled}
              onChange={(event) => setField("enabled", event.target.checked)}
            />{" "}
            启用这个产品（停用＝从所有清单里消失，已通过的订阅与历史账都保留）
          </label>
          <div style={PAGE.row}>
            <button type="submit" data-tone="primary" disabled={saving}>
              {saving ? "提交中..." : form.mode === "create" ? "提交登记" : "提交改写"}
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
