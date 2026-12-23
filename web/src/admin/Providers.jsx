import { useEffect, useState } from "react";
import { ListEditor } from "../shared/components/ListEditor.jsx";
import { adminApi, adminErrorText } from "../shared/api/admin.js";
import { PROVIDER_ENABLED_STATES, PROVIDER_FIELD_HINTS, PROVIDER_TOKEN_STATES, emptyProviderForm, providerFormFromRow } from "./labels.js";
import { PAGE, TONE } from "../shared/ui.jsx";

export default function Providers({ reloadSeq }) {
  const [providers, setProviders] = useState([]);
  const [protocolOptions, setProtocolOptions] = useState([]);
  const [protocolDefault, setProtocolDefault] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState("");

  async function loadProviders() {
    try {
      const response = await adminApi.listModelProviders();
      if (!response.ok) {
        setProviders([]);
        setError(await adminErrorText(response, "读取模型厂商列表"));
        return;
      }
      setProviders(await response.json());
      setError("");
    } catch (requestError) {
      setProviders([]);
      setError(requestError.message || "读取模型厂商列表失败");
    }
  }

  async function loadProtocols() {
    try {
      const response = await adminApi.listProtocols();
      if (!response.ok) {
        setProtocolOptions([]);
        setError(await adminErrorText(response, "读取协议目录"));
        return;
      }
      const data = await response.json();
      setProtocolOptions(Array.isArray(data.protocols) ? data.protocols : []);
      setProtocolDefault(data.default || "");
    } catch (requestError) {
      setProtocolOptions([]);
      setError(requestError.message || "读取协议目录失败");
    }
  }

  async function loadRegistry() {
    await Promise.all([loadProviders(), loadProtocols()]);
  }

  useEffect(() => {
    loadRegistry();
  }, [reloadSeq]);

  function openCreateForm() {
    setMessage("");
    setConfirmDeleteId("");
    setForm({ ...emptyProviderForm(), protocol: protocolDefault });
  }

  function openEditForm(row) {
    setMessage("");
    setConfirmDeleteId("");
    setForm(providerFormFromRow(row));
  }

  function setField(field, value) {
    setForm((current) => ({ ...current, [field]: value }));
  }

  async function submitForm(event) {
    event.preventDefault();
    if (!form) return;
    setMessage("");
    const creating = form.mode === "create";
    const providerId = form.providerId.trim();
    const baseUrl = form.base_url.trim();
    const draftProtocol = form.protocol || protocolDefault;
    if (creating && !/^[a-z0-9][a-z0-9_-]{0,59}$/.test(providerId)) {
      setMessage(
        "厂商标识格式不合规则：需以小写字母或数字开头，后接小写字母、数字、下划线或短横线，总长 1～60 字符。此请求未发送，后端不会被改动。",
      );
      return;
    }
    if ((creating || baseUrl) && !/^https?:\/\/[^/]+/i.test(baseUrl)) {
      setMessage(
        creating
          ? "API 地址必须以 http:// 或 https:// 开头并带主机名，否则后端返回 422。请改正后再提交；仅平台默认行可以留空。"
          : "API 地址必须以 http:// 或 https:// 开头并带主机名，否则后端返回 422。留空表示保留该厂商现有地址，不会改动。",
      );
      return;
    }
    const payload = {
      name: form.name.trim(),
      protocol: draftProtocol,
      models: form.models.map((item) => item.trim()).filter(Boolean),
      capabilities: form.capabilities.map((item) => item.trim()).filter(Boolean),
      reasoning_model_pattern: form.reasoning_model_pattern.trim() || null,
      default_model: form.default_model.trim(),
      fallback_providers: form.fallback_providers.map((item) => item.trim()).filter(Boolean),
      runtime_provider_ref: form.runtime_provider_ref.trim(),
      enabled: form.enabled,
    };
    if (creating || baseUrl) payload.base_url = baseUrl;
    if (form.api_token) payload.api_token = form.api_token;
    if (form.clear_api_token) payload.clear_api_token = true;
    if (creating) payload.id = providerId;
    setSaving(true);
    try {
      const response = creating
        ? await adminApi.createModelProvider(payload)
        : await adminApi.updateModelProvider(providerId, payload);
      if (!response.ok) {
        setMessage(await adminErrorText(response, creating ? "新建模型厂商" : "保存模型厂商"));
        return;
      }
      const saved = await response.json();
      await loadProviders();
      if (creating) setForm(null);
      else setForm(providerFormFromRow(saved));
      setMessage(
        creating
          ? `模型厂商「${saved.name}」（标识 ${saved.id}）已新建，共 ${saved.models.length} 个型号已登记`
          : `模型厂商「${saved.name}」已保存：型号 ${saved.models.length} 个、备选 ${saved.fallback_providers.length} 个、密钥${saved.api_token_configured ? "已配置" : "未配置"}`,
      );
    } catch (requestError) {
      setMessage(requestError.message || "保存模型厂商失败");
    } finally {
      setSaving(false);
    }
  }

  async function toggleEnabled(row) {
    setMessage("");
    const actionText = row.enabled ? "停用模型厂商" : "启用模型厂商";
    try {
      const response = await adminApi.updateModelProvider(row.id, { enabled: !row.enabled });
      if (!response.ok) {
        setMessage(await adminErrorText(response, actionText));
        return;
      }
      await loadProviders();
      setMessage(
        `模型厂商「${row.name}」已${row.enabled ? "停用" : "启用"}；停用可逆，选中它的 Agent 在停用期间调用会报 provider disabled`,
      );
    } catch (requestError) {
      setMessage(requestError.message || `${actionText}失败`);
    }
  }

  async function remove(row) {
    if (confirmDeleteId !== row.id) {
      setConfirmDeleteId(row.id);
      setMessage(
        `即将删除模型厂商「${row.name}」（标识 ${row.id}）。这是不可逆操作：被 Agent 引用或被其他行当作备选时后端会返回 409 并点名占用数。请再点一次「确认删除」。`,
      );
      return;
    }
    setConfirmDeleteId("");
    setMessage("");
    try {
      const response = await adminApi.deleteModelProvider(row.id);
      if (!response.ok) {
        setMessage(await adminErrorText(response, "删除模型厂商"));
        return;
      }
      if (form?.mode === "edit" && form.providerId === row.id) setForm(null);
      await loadProviders();
      setMessage(`模型厂商「${row.name}」（标识 ${row.id}）已删除，列表已刷新`);
    } catch (requestError) {
      setMessage(requestError.message || "删除模型厂商失败");
    }
  }

  function providerField(field, label, value, options = {}) {
    const { type = "text", hintKey = field, ...extra } = options;
    return (
      <label style={PAGE.labelBlock}>
        {label}
        <input
          type={type}
          value={value}
          onChange={(event) => setField(field, event.target.value)}
          autoComplete="off"
          {...extra}
        />
        <small style={{ color: TONE.muted }}>{PROVIDER_FIELD_HINTS[hintKey]}</small>
      </label>
    );
  }

  return (
    <section style={PAGE.section}>
      <h2>模型厂商</h2>
      <p style={{ color: TONE.muted }}>
        这里管理的是平台层的模型服务商（Hermes Provider）：每一行对应数据表 model_providers 的一条记录，租户创建
        Agent 时能选到哪些服务商、能选到哪些型号、失败后按什么顺序降级，都由这些行决定。它与运行时层的 OpenCode
        Provider 是两层不同的东西、互不引用，本节的「运行时引用」只是把 OpenCode 侧的标识记在行上。
        密钥只在保存时发送并在后端加密落库，页面和接口都只会看到「是否已配置」，永远不会回显明文。
      </p>
      <div style={{ ...PAGE.row, marginBottom: 12 }}>
        <button type="button" onClick={loadRegistry} disabled={saving}>
          刷新列表与协议
        </button>
        <button type="button" onClick={openCreateForm} disabled={saving}>
          新建厂商
        </button>
      </div>
      <p style={{ color: error ? TONE.danger : TONE.muted }}>
        模型厂商清单：当前 {providers.length} 行。
        {providers.length === 0 &&
          " 0 行表示还没有从 /v1/admin/model-providers 读到数据（未登录、请求失败或库里确实没有行都会计为 0，请看下方红色提示区分）。"}
        {providers.length > 0 &&
          ` 其中已启用 ${providers.filter((row) => row.enabled).length} 行、已停用 ${providers.filter((row) => !row.enabled).length} 行、内置 ${providers.filter((row) => row.builtin).length} 行（内置行只允许停用，不允许删除）。`}
      </p>
      {error && <p style={{ color: TONE.danger }}>列表读取错误：{error}</p>}
      {message && <p role="status">{message}</p>}
      {providers.length > 0 && (
        <div style={{ display: "grid", gap: 16 }}>
          {providers.map((row) => (
            <article key={row.id} style={PAGE.card}>
              <div style={PAGE.rowBaseline}>
                <strong style={{ wordBreak: "break-all" }}>{row.name}</strong>
                <span style={{ color: TONE.muted, wordBreak: "break-all" }}>标识 {row.id}</span>
                <span style={{ color: row.enabled ? TONE.ok : TONE.danger }}>{row.enabled ? "已启用" : "已停用"}</span>
                {row.builtin && <span style={{ color: TONE.muted }}>内置行</span>}
              </div>
              <dl style={PAGE.dl}>
                <dt style={{ color: TONE.muted }}>API 地址</dt>
                <dd style={{ margin: 0, wordBreak: "break-all" }}>
                  {row.base_url || "未填写（平台默认行改用部署变量 OPENAI_API_BASE，不是读取失败）"}
                </dd>
                <dt style={{ color: TONE.muted }}>协议</dt>
                <dd style={{ margin: 0 }}>{row.protocol}</dd>
                <dt style={{ color: TONE.muted }}>能力声明</dt>
                <dd style={{ margin: 0, wordBreak: "break-all" }}>
                  {row.capabilities.length
                    ? `共 ${row.capabilities.length} 项：${row.capabilities.join("、")}`
                    : "共 0 项：该行没有标注任何能力（后端不据此拦截请求）"}
                </dd>
                <dt style={{ color: TONE.muted }}>型号清单</dt>
                <dd style={{ margin: 0, wordBreak: "break-all" }}>
                  {row.models.length
                    ? `共声明 ${row.models.length} 个型号：${row.models.join("、")}`
                    : "共声明 0 个型号：租户侧选择器列不出型号，自建行需在本节补填"}
                </dd>
                <dt style={{ color: TONE.muted }}>默认型号</dt>
                <dd style={{ margin: 0, wordBreak: "break-all" }}>
                  {row.default_model || "未设置：降级到本厂商且原型号不在清单内时会跳过本厂商"}
                </dd>
                <dt style={{ color: TONE.muted }}>备选降级序</dt>
                <dd style={{ margin: 0, wordBreak: "break-all" }}>
                  {row.fallback_providers.length
                    ? `按顺序共 ${row.fallback_providers.length} 家：${row.fallback_providers
                        .map((id, index) => `${index + 1}. ${id}`)
                        .join(" → ")}`
                    : "共 0 家备选：本厂商失败后不再降级，任务直接报错"}
                </dd>
                <dt style={{ color: TONE.muted }}>运行时引用</dt>
                <dd style={{ margin: 0, wordBreak: "break-all" }}>
                  {row.runtime_provider_ref || "未填写：运行时层改用部署变量 OPENCODE_PROVIDER 的值"}
                </dd>
                <dt style={{ color: TONE.muted }}>推理型号正则</dt>
                <dd style={{ margin: 0, wordBreak: "break-all" }}>
                  {row.reasoning_model_pattern || "未设置：本厂商一律按模型默认推理，不下发 reasoning_effort"}
                </dd>
                <dt style={{ color: TONE.muted }}>启用状态</dt>
                <dd style={{ margin: 0 }}>{PROVIDER_ENABLED_STATES[String(row.enabled)]}</dd>
                <dt style={{ color: TONE.muted }}>密钥</dt>
                <dd style={{ margin: 0 }}>{PROVIDER_TOKEN_STATES[String(row.api_token_configured)]}</dd>
              </dl>
              <div className="row-actions" style={{ marginTop: 12 }}>
                <button type="button" onClick={() => openEditForm(row)} disabled={saving}>
                  编辑
                </button>
                <button type="button" onClick={() => toggleEnabled(row)} disabled={saving}>
                  {row.enabled ? "停用" : "启用"}
                </button>
                {row.builtin ? (
                  <button type="button" disabled title="内置厂商只可停用，不可删除">
                    删除（内置行禁止）
                  </button>
                ) : (
                  <button
                    type="button"
                    data-tone={confirmDeleteId === row.id ? "danger" : undefined}
                    onClick={() => remove(row)}
                    disabled={saving}
                  >
                    {confirmDeleteId === row.id ? "确认删除" : "删除"}
                  </button>
                )}
              </div>
              {row.builtin && (
                <p style={{ color: TONE.faint, fontSize: 12, margin: "8px 0 0" }}>
                  内置行由代码定义并在首次列表读取时落库：DELETE 会返回 409 并要求改用停用，此处已禁用删除按钮。
                </p>
              )}
            </article>
          ))}
        </div>
      )}
      {form &&
        (() => {
          const creating = form.mode === "create";
          const fallbackCandidates = providers.filter((row) => row.id !== form.providerId);
          function setFallbackItem(index, value) {
            const next = [...form.fallback_providers];
            next[index] = value;
            setField("fallback_providers", next);
          }
          function moveFallback(index, delta) {
            const target = index + delta;
            if (target < 0 || target >= form.fallback_providers.length) return;
            const next = [...form.fallback_providers];
            const [row] = next.splice(index, 1);
            next.splice(target, 0, row);
            setField("fallback_providers", next);
          }
          return (
            <form onSubmit={submitForm} style={{ marginTop: 16, borderTop: "1px solid var(--line-soft)", paddingTop: 16 }}>
              <h3>{creating ? "新建模型厂商" : `编辑模型厂商 ${form.providerId}`}</h3>
              {creating
                ? providerField("providerId", "厂商标识（创建后不可改）", form.providerId, {
                    required: true,
                    hintKey: "id",
                    placeholder: "例如 my-vendor",
                  })
                : null}
              {providerField("name", "显示名", form.name, { placeholder: form.providerId || "留空即按标识显示" })}
              {providerField("base_url", "API 地址", form.base_url, { placeholder: "https://api.example.com/v1" })}
              <label style={PAGE.labelBlock}>
                协议（候选项来自协议目录接口，共 {protocolOptions.length} 项）
                <select value={form.protocol || protocolDefault} onChange={(event) => setField("protocol", event.target.value)}>
                  {protocolOptions.length === 0 && (
                    <option value={protocolDefault}>{protocolDefault || "未取到协议目录"}</option>
                  )}
                  {protocolOptions.map((item) => (
                    <option key={item} value={item}>
                      {item}
                      {item === protocolDefault ? "（协议目录默认值）" : ""}
                    </option>
                  ))}
                </select>
                <small style={{ color: TONE.muted }}>{PROVIDER_FIELD_HINTS.protocol}</small>
              </label>
              <div style={{ display: "grid", gap: 6, marginBottom: 12 }}>
                <span>型号清单（有序，当前 {form.models.length} 项）</span>
                <small style={{ color: TONE.muted }}>{PROVIDER_FIELD_HINTS.models}</small>
                <ListEditor
                  label="型号"
                  items={form.models}
                  onChange={(next) => setField("models", next)}
                  placeholder="型号 ID，例如 qwen-plus"
                  addLabel="添加一个型号"
                />
              </div>
              <div style={{ display: "grid", gap: 6, marginBottom: 12 }}>
                <span>能力声明（当前 {form.capabilities.length} 项）</span>
                <small style={{ color: TONE.muted }}>{PROVIDER_FIELD_HINTS.capabilities}</small>
                <ListEditor
                  label="能力"
                  items={form.capabilities}
                  onChange={(next) => setField("capabilities", next)}
                  placeholder="例如 chat、vision、tools"
                  addLabel="添加一项能力"
                />
              </div>
              {providerField("default_model", "默认型号", form.default_model, {
                list: "provider-default-model-options",
                placeholder: "留空表示不设兜底型号",
              })}
              <datalist id="provider-default-model-options">
                {form.models.filter(Boolean).map((name) => (
                  <option key={name} value={name} />
                ))}
              </datalist>
              <div style={{ display: "grid", gap: 6, marginBottom: 12 }}>
                <span>备选降级序（有序，当前 {form.fallback_providers.length} 家）</span>
                <small style={{ color: TONE.muted }}>{PROVIDER_FIELD_HINTS.fallback_providers}</small>
                {form.fallback_providers.length === 0 && (
                  <small style={{ color: TONE.muted }}>当前 0 家备选：本厂商失败后没有下一家可试，任务直接报错。</small>
                )}
                {form.fallback_providers.map((value, index) => (
                  <div key={`fallback-${index}`} style={PAGE.twoCol}>
                    <select
                      value={value}
                      aria-label={`备选降级序第 ${index + 1} 家`}
                      onChange={(event) => setFallbackItem(index, event.target.value)}
                    >
                      <option value="">请选择要降级的厂商标识</option>
                      {fallbackCandidates.map((row) => (
                        <option key={row.id} value={row.id}>
                          {index + 1}. {row.id}（{row.name}）{row.enabled ? "" : "— 已停用，降级到它会记 skipped"}
                        </option>
                      ))}
                    </select>
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                      <button type="button" onClick={() => moveFallback(index, -1)} disabled={index === 0}>
                        上移
                      </button>
                      <button
                        type="button"
                        onClick={() => moveFallback(index, 1)}
                        disabled={index === form.fallback_providers.length - 1}
                      >
                        下移
                      </button>
                      <button
                        type="button"
                        onClick={() => setField("fallback_providers", form.fallback_providers.filter((_, i) => i !== index))}
                      >
                        删除本家
                      </button>
                    </div>
                  </div>
                ))}
                <div>
                  <button type="button" onClick={() => setField("fallback_providers", [...form.fallback_providers, ""])}>
                    添加一家备选
                  </button>
                </div>
              </div>
              {providerField("reasoning_model_pattern", "推理型号正则", form.reasoning_model_pattern, {
                placeholder: "留空表示本厂商不下发 reasoning_effort",
              })}
              {providerField("runtime_provider_ref", "运行时引用（OpenCode 侧标识）", form.runtime_provider_ref, {
                placeholder: "留空即改用部署默认",
              })}
              {providerField(
                "api_token",
                `API Key${form.tokenConfigured ? "（已配置；留空即保留现有密钥）" : ""}`,
                form.api_token,
                {
                  type: "password",
                  autoComplete: "new-password",
                  placeholder: form.tokenConfigured ? "留空以保留现有密钥" : "输入该厂商的 API Key",
                },
              )}
              {!creating && form.tokenConfigured && (
                <label style={PAGE.labelBlock}>
                  <span style={PAGE.row}>
                    <input
                      type="checkbox"
                      checked={form.clear_api_token}
                      onChange={(event) => setField("clear_api_token", event.target.checked)}
                    />
                    清除已存的厂商级密钥
                  </span>
                  <small style={{ color: TONE.muted }}>{PROVIDER_FIELD_HINTS.clear_api_token}</small>
                </label>
              )}
              <label style={PAGE.labelBlock}>
                <span style={PAGE.row}>
                  <input type="checkbox" checked={form.enabled} onChange={(event) => setField("enabled", event.target.checked)} />
                  本行启用
                </span>
                <small style={{ color: TONE.muted }}>{PROVIDER_FIELD_HINTS.enabled}</small>
              </label>
              <div style={PAGE.row}>
                <button type="submit" data-tone="primary" disabled={saving}>
                  {saving ? "提交中..." : creating ? "创建厂商" : "保存修改"}
                </button>
                <button type="button" onClick={() => setForm(null)} disabled={saving}>
                  取消（关闭表单，不发送请求）
                </button>
              </div>
            </form>
          );
        })()}
    </section>
  );
}
