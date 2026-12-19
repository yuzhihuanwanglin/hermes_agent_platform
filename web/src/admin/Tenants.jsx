import { useEffect, useState } from "react";
import { adminApi, adminErrorText } from "../shared/api/admin.js";
import {
  TENANT_DEPENDENT_LABELS,
  TENANT_FIELD_HINTS,
  TENANT_STATUS_LABELS,
  emptyTenantForm,
  tenantDependencyCounts,
  tenantFormFromRow,
} from "./labels.js";
import { PAGE, TONE } from "../shared/ui.jsx";

export default function Tenants({ reloadSeq, onMutated }) {
  const [tenants, setTenants] = useState([]);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState(null);
  const [confirmId, setConfirmId] = useState("");
  const [ack, setAck] = useState(false);
  const [blockers, setBlockers] = useState(null);
  const [createdTenant, setCreatedTenant] = useState(null);

  async function load() {
    try {
      const response = await adminApi.listTenants();
      if (!response.ok) {
        setTenants([]);
        setError(await adminErrorText(response, "读取租户列表"));
        return;
      }
      const data = await response.json();
      setTenants(Array.isArray(data) ? data : []);
      setError("");
    } catch (requestError) {
      setTenants([]);
      setError(requestError.message || "读取租户列表失败");
    }
  }

  useEffect(() => {
    load();
  }, [reloadSeq]);

  function resetConfirm() {
    setConfirmId("");
    setAck(false);
    setBlockers(null);
  }

  function openCreateForm() {
    setMessage("");
    setCreatedTenant(null);
    resetConfirm();
    setForm(emptyTenantForm());
  }

  function openEditForm(row) {
    setMessage("");
    setCreatedTenant(null);
    resetConfirm();
    setForm(tenantFormFromRow(row));
  }

  function closeForm() {
    setForm(null);
    setCreatedTenant(null);
  }

  function setField(field, value) {
    setForm((current) => ({ ...current, [field]: value }));
  }

  async function submitForm(event) {
    event.preventDefault();
    if (!form) return;
    setMessage("");
    const creating = form.mode === "create";
    const name = form.name.trim();
    const limit = Number(form.concurrency_limit);
    if (!name || name.length > 200) {
      setMessage("租户名称去掉首尾空格后需为 1～200 个字符。此请求未发送，后端不会被改动。");
      return;
    }
    if (!Number.isInteger(limit) || limit < 1 || limit > 10000) {
      setMessage("并发上限需为 1～10000 的整数。此请求未发送，后端不会被改动。");
      return;
    }
    const payload = {};
    if (creating) {
      if (form.api_key.length < 16 || form.api_key.length > 128) {
        setMessage("租户 API Key 需为 16～128 个字符（按字符数计，含首尾空格）。此请求未发送，后端不会被改动。");
        return;
      }
      payload.name = name;
      payload.api_key = form.api_key;
      payload.concurrency_limit = limit;
    } else {
      const row = tenants.find((item) => item.id === form.tenantId);
      if (name !== (row?.name || "")) payload.name = name;
      if (limit !== row?.concurrency_limit) payload.concurrency_limit = limit;
      if (!Object.keys(payload).length) {
        setMessage(
          "名称与并发上限都和当前值相同，此请求未发送（后端对空改动返回 422）。要停用或启用请用列表里的「停用／启用」按钮。",
        );
        return;
      }
    }
    setSaving(true);
    try {
      const response = creating ? await adminApi.createTenant(payload) : await adminApi.updateTenant(form.tenantId, payload);
      if (response.status === 409 && creating) {
        setMessage(
          "这把 API Key 与已有租户重复（后端返回 409，API key already exists）。请换一把再提交；本请求未新建任何租户，列表未改动。",
        );
        return;
      }
      if (!response.ok) {
        setMessage(await adminErrorText(response, creating ? "新建租户" : "保存租户"));
        return;
      }
      const saved = await response.json();
      await load();
      onMutated();
      if (creating) {
        setCreatedTenant({ id: saved.id, name: saved.name, apiKey: saved.api_key });
        setForm(null);
        setMessage(
          `租户「${saved.name}」（标识 ${saved.id}）已新建，并发上限 ${saved.concurrency_limit}。这把密钥只在下框里显示这一次，关闭表单或刷新页面后接口只会再返回哈希前缀。`,
        );
      } else {
        setForm(tenantFormFromRow(saved));
        setMessage(
          `租户「${saved.name}」已保存：当前并发上限 ${saved.concurrency_limit}；密钥列显示的仍是哈希前缀，不是明文。`,
        );
      }
    } catch (requestError) {
      setMessage(requestError.message || "保存租户失败");
    } finally {
      setSaving(false);
    }
  }

  async function toggleStatus(row) {
    setMessage("");
    resetConfirm();
    const suspending = row.status === "active";
    try {
      const response = await adminApi.updateTenant(row.id, { status: suspending ? "suspended" : "active" });
      if (!response.ok) {
        setMessage(await adminErrorText(response, suspending ? "停用租户" : "启用租户"));
        return;
      }
      const saved = await response.json();
      await load();
      setMessage(
        suspending
          ? `租户「${saved.name}」已停用：该密钥再调租户接口会返回 401；管理员后台本来就不能代打租户接口（一律 403），停用可逆，点「启用」即恢复。`
          : `租户「${saved.name}」已启用：该密钥恢复调用租户接口。`,
      );
    } catch (requestError) {
      setMessage(requestError.message || (suspending ? "停用租户失败" : "启用租户失败"));
    }
  }

  async function remove(row) {
    setMessage("");
    if (confirmId !== row.id) {
      setConfirmId(row.id);
      setBlockers(null);
      setAck(false);
      return;
    }
    if (!ack) {
      setMessage("请先勾选下方的确认项，再点「确认删除」；此请求未发送。");
      return;
    }
    setSaving(true);
    try {
      const response = await adminApi.deleteTenant(row.id);
      if (response.status === 409) {
        const data = await response.json().catch(() => ({}));
        setBlockers({
          id: row.id,
          name: row.name,
          counts: tenantDependencyCounts(data.detail),
          detail: data.detail || "",
        });
        setMessage(
          `租户「${row.name}」未被删除：后端返回 409，下面逐项列出它仍持有的记录数。请先清理这些记录，或改用「停用」。`,
        );
        return;
      }
      if (!response.ok) {
        setMessage(await adminErrorText(response, "删除租户"));
        return;
      }
      resetConfirm();
      if (form?.mode === "edit" && form.tenantId === row.id) closeForm();
      await load();
      onMutated();
      setMessage(
        `租户「${row.name}」（标识 ${row.id}）已删除：删除时该租户名下没有任何记录，此操作不可逆，列表与总览已刷新。`,
      );
    } catch (requestError) {
      setMessage(requestError.message || "删除租户失败");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section style={PAGE.section}>
      <h2>租户管理</h2>
      <p style={{ color: TONE.muted }}>
        租户是数据隔离与并发上限的根对象：Agent、任务、文件资产和记忆都挂在租户下面，这一节只认页面顶部填写的管理员
        API Key，不需要任何租户自己的密钥。新建时这把租户密钥由管理员自己填，创建成功后明文只在该页面显示一次，之后所有接口只返回它的哈希前缀，后端也不提供改密钥的入口。
      </p>
      <div style={{ ...PAGE.row, marginBottom: 12 }}>
        <button type="button" onClick={load} disabled={saving}>
          刷新租户列表
        </button>
        <button type="button" onClick={openCreateForm} disabled={saving}>
          新建租户
        </button>
      </div>
      <p style={{ color: error ? TONE.danger : TONE.muted }}>
        租户清单：当前读到 {tenants.length} 个。
        {tenants.length === 0 &&
          " 0 表示没有从 /v1/admin/tenants 读到任何行（管理员 Key 无效、请求失败或库里确实还没有租户都会显示成 0，看下方的红色提示区分前两种）。"}
        {tenants.length > 0 &&
          ` 其中启用中 ${tenants.filter((row) => row.status === "active").length} 个、已停用 ${
            tenants.filter((row) => row.status !== "active").length
          } 个。后端按创建时间倒序返回，但列表接口不回创建时间字段，所以这里不显示时间。`}
      </p>
      {error && <p style={{ color: TONE.danger }}>租户列表读取错误：{error}</p>}
      {message && <p role="status">{message}</p>}
      {createdTenant && (
        <article style={PAGE.cardOk}>
          <strong>新租户的密钥（只在这里显示一次）</strong>
          <p style={{ margin: "8px 0" }}>
            租户「{createdTenant.name}」（标识 {createdTenant.id}）
          </p>
          <code style={PAGE.keyBox}>{createdTenant.apiKey}</code>
          <p style={{ color: TONE.danger, fontSize: 13, margin: "8px 0 0" }}>
            现在就把它交给对应租户：这把 Key 只在租户自己的工作台页面（/tenant/）填写，本页不能拿它代打租户接口。本页不保存它，关闭表单或刷新页面后接口只会再返回哈希前缀；密钥本身无法改动或重置（编辑接口只接受名称、状态、并发上限三样），丢了只能另建租户。
          </p>
        </article>
      )}
      {blockers && (
        <article style={PAGE.cardDanger}>
          <strong style={{ color: TONE.danger }}>
            删除被拒：租户「{blockers.name}」仍持有记录（后端返回 HTTP 409，未删除任何东西）
          </strong>
          {Object.keys(blockers.counts).length > 0 ? (
            <ul style={{ margin: "8px 0" }}>
              {Object.entries(blockers.counts).map(([field, count]) => (
                <li key={field}>
                  {TENANT_DEPENDENT_LABELS[field] || field}：{count}
                </li>
              ))}
            </ul>
          ) : (
            <p style={{ margin: "8px 0" }}>这次没能从后端正文里解析出「类别=数字」形式的计数，原话见下面一行。</p>
          )}
          {blockers.detail && (
            <p style={{ color: TONE.faint, fontSize: 12, wordBreak: "break-all", margin: 0 }}>后端原文：{blockers.detail}</p>
          )}
        </article>
      )}
      {tenants.length > 0 && (
        <div style={{ display: "grid", gap: 16 }}>
          {tenants.map((row) => (
            <article key={row.id} style={PAGE.card}>
              <div style={PAGE.rowBaseline}>
                <strong style={{ wordBreak: "break-all" }}>{row.name}</strong>
                <span style={{ color: TONE.muted, wordBreak: "break-all" }}>标识 {row.id}</span>
                <span style={{ color: row.status === "active" ? TONE.ok : TONE.danger }}>
                  {row.status === "active" ? "启用中" : "已停用"}
                </span>
              </div>
              <dl style={PAGE.dl}>
                <dt style={{ color: TONE.muted }}>状态含义</dt>
                <dd style={{ margin: 0 }}>{TENANT_STATUS_LABELS[row.status] || `未识别的状态值 ${row.status}`}</dd>
                <dt style={{ color: TONE.muted }}>并发任务上限</dt>
                <dd style={{ margin: 0 }}>
                  {row.concurrency_limit}：该租户处于排队中或运行中的任务数达到这个值时，新的任务提交返回 429。
                </dd>
                <dt style={{ color: TONE.muted }}>密钥前缀</dt>
                <dd style={{ margin: 0, wordBreak: "break-all" }}>
                  {row.api_key || "接口未回该字段"} — {TENANT_FIELD_HINTS.api_key_mask}
                </dd>
              </dl>
              <div style={{ ...PAGE.row, marginTop: 12 }}>
                <button type="button" onClick={() => openEditForm(row)} disabled={saving}>
                  编辑
                </button>
                <button type="button" onClick={() => toggleStatus(row)} disabled={saving}>
                  {row.status === "active" ? "停用" : "启用"}
                </button>
                {confirmId === row.id ? (
                  <button type="button" onClick={resetConfirm} disabled={saving}>
                    取消删除
                  </button>
                ) : (
                  <button type="button" onClick={() => remove(row)} disabled={saving}>
                    删除
                  </button>
                )}
              </div>
              {confirmId === row.id && (
                <div style={{ border: `1px solid ${TONE.danger}`, borderRadius: 10, padding: 12, marginTop: 12 }}>
                  <strong style={{ color: TONE.danger }}>
                    二次确认：删除租户「{row.name}」（标识 {row.id}）
                  </strong>
                  <p style={{ fontSize: 13, margin: "8px 0" }}>
                    删除不可逆，密钥也无法改动或重置。后端会先检查该租户名下的 Agent、任务、文件资产、长期记忆与记忆会话：只要有一类不为
                    0，就返回 409 并逐项报数、一条记录都不删；只有五类全为 0 才会真的删除这个租户。这份计数只能这样取，列表接口不回这些字段。
                  </p>
                  <label style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
                    <input type="checkbox" checked={ack} onChange={(event) => setAck(event.target.checked)} />
                    我已确认不再需要租户「{row.name}」，并知道删除后无法恢复
                  </label>
                  <div style={{ marginTop: 8 }}>
                    <button type="button" onClick={() => remove(row)} disabled={saving}>
                      {blockers?.id === row.id ? "再次尝试删除（上一次 409 显示仍有依赖）" : "确认删除"}
                    </button>
                  </div>
                </div>
              )}
            </article>
          ))}
        </div>
      )}
      {form && (
        <form onSubmit={submitForm} style={{ marginTop: 16, borderTop: "1px solid #e5e7eb", paddingTop: 16 }}>
          <h3>{form.mode === "create" ? "新建租户" : `编辑租户 ${form.tenantId}`}</h3>
          <label style={PAGE.labelBlock}>
            租户名称
            <input
              value={form.name}
              onChange={(event) => setField("name", event.target.value)}
              placeholder="例如 内部研发租户"
              maxLength={200}
              autoComplete="off"
              required
            />
            <small style={{ color: TONE.muted }}>{TENANT_FIELD_HINTS.name}</small>
          </label>
          {form.mode === "create" ? (
            <label style={PAGE.labelBlock}>
              租户 API Key（由你自填，创建后无法再查看或改动）
              <input
                type="text"
                value={form.api_key}
                onChange={(event) => setField("api_key", event.target.value)}
                placeholder="给这个租户起一把 16～128 字符的密钥"
                autoComplete="new-password"
                minLength={16}
                maxLength={128}
                required
              />
              <small style={{ color: form.api_key.length >= 16 && form.api_key.length <= 128 ? TONE.ok : TONE.danger }}>
                当前 {form.api_key.length} 个字符，合规区间 16～128（按字符数计，首尾空格也算）。
              </small>
              <small style={{ color: TONE.muted }}>{TENANT_FIELD_HINTS.api_key}</small>
            </label>
          ) : (
            <p style={{ color: TONE.muted, fontSize: 13, marginBottom: 12 }}>
              密钥不参与编辑，当前显示 {form.keyMask || "（接口未回前缀）"}。{TENANT_FIELD_HINTS.api_key_mask}
            </p>
          )}
          <label style={PAGE.labelBlock}>
            并发任务上限
            <input
              type="number"
              value={form.concurrency_limit}
              onChange={(event) => setField("concurrency_limit", event.target.value === "" ? "" : Number(event.target.value))}
              min={1}
              max={10000}
              step={1}
              required
            />
            <small style={{ color: TONE.muted }}>{TENANT_FIELD_HINTS.concurrency_limit}</small>
          </label>
          {form.mode === "edit" && (
            <p style={{ color: TONE.muted, fontSize: 13, marginBottom: 12 }}>
              本表单只提交改动过的名称与并发上限；要停用或启用请用列表里的「停用／启用」按钮，那样改的是状态字段。
            </p>
          )}
          <div style={PAGE.row}>
            <button type="submit" disabled={saving}>
              {saving ? "提交中..." : form.mode === "create" ? "创建租户" : "保存修改"}
            </button>
            <button type="button" onClick={closeForm} disabled={saving}>
              取消（关闭表单，不发送请求）
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
