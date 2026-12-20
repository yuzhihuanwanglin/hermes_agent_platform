import { errorText, readJson, send } from "./http.js";

const STORAGE_KEY = "admin_key";

export function readAdminKey() {
  try {
    return sessionStorage.getItem(STORAGE_KEY) || "";
  } catch (error) {
    return "";
  }
}

export function writeAdminKey(value) {
  try {
    if (value) sessionStorage.setItem(STORAGE_KEY, value);
    else sessionStorage.removeItem(STORAGE_KEY);
  } catch (error) {
    /* 隐私模式下 sessionStorage 不可用：凭据只留在页面内存里 */
  }
}

export function clearAdminKey() {
  writeAdminKey("");
}

export const ADMIN_KEY_MISSING_MESSAGE =
  "这一节没有发送任何请求：页面里还没有管理员 API Key。空着提交只会让后端把这台机器记成失败认证，攒够上限就整档限流，所以在页面就拦下。请填入 Key 后点顶部的「查询」。";

function call(path, options) {
  const token = readAdminKey();
  if (!token) return Promise.reject(new Error(ADMIN_KEY_MISSING_MESSAGE));
  return send(path, { ...options, token });
}

export const adminApi = {
  overview: () => call("/v1/admin/overview"),
  listAgents: () => call("/v1/admin/agents"),

  usageOverview: ({ period, tenantId, productId }) => {
    const query = new URLSearchParams({ period });
    if (tenantId) query.set("tenant_id", tenantId);
    if (productId) query.set("product_id", productId);
    return call(`/v1/admin/marketplace/usage-overview?${query.toString()}`);
  },

  listModelProducts: () => call("/v1/admin/model-products"),
  createModelProduct: (body) => call("/v1/admin/model-products", { method: "POST", body }),
  getModelProduct: (id) => call(`/v1/admin/model-products/${encodeURIComponent(id)}`),
  updateModelProduct: (id, body) =>
    call(`/v1/admin/model-products/${encodeURIComponent(id)}`, { method: "PATCH", body }),
  deleteModelProduct: (id) =>
    call(`/v1/admin/model-products/${encodeURIComponent(id)}`, { method: "DELETE" }),
  listPublications: (id) => call(`/v1/admin/model-products/${encodeURIComponent(id)}/publications`),
  replacePublications: (id, targets) =>
    call(`/v1/admin/model-products/${encodeURIComponent(id)}/publications`, { method: "PUT", body: { targets } }),

  listSubscriptions: (status) =>
    call(
      status
        ? `/v1/admin/marketplace/subscriptions?status=${encodeURIComponent(status)}`
        : "/v1/admin/marketplace/subscriptions",
    ),
  decideSubscription: (id, decision) =>
    call(`/v1/admin/marketplace/subscriptions/${encodeURIComponent(id)}/decision`, {
      method: "POST",
      body: { decision },
    }),

  listQuotas: ({ tenantId, productId }) => {
    const query = new URLSearchParams();
    if (tenantId) query.set("tenant_id", tenantId);
    if (productId) query.set("product_id", productId);
    const tail = query.toString();
    return call(`/v1/admin/marketplace/quotas${tail ? `?${tail}` : ""}`);
  },
  saveQuota: (body) => call("/v1/admin/marketplace/quotas", { method: "PUT", body }),
  removeQuota: ({ tenantId, productId, period }) => {
    const query = new URLSearchParams({ tenant_id: tenantId, product_id: productId, period });
    return call(`/v1/admin/marketplace/quotas?${query.toString()}`, { method: "DELETE" });
  },

  listTenants: () => call("/v1/admin/tenants"),
  createTenant: (body) => call("/v1/admin/tenants", { method: "POST", body }),
  updateTenant: (id, body) =>
    call(`/v1/admin/tenants/${encodeURIComponent(id)}`, { method: "PATCH", body }),
  deleteTenant: (id) => call(`/v1/admin/tenants/${encodeURIComponent(id)}`, { method: "DELETE" }),

  listModelProviders: () => call("/v1/admin/model-providers"),
  listProtocols: () => call("/v1/admin/model-providers/protocols"),
  createModelProvider: (body) => call("/v1/admin/model-providers", { method: "POST", body }),
  updateModelProvider: (id, body) =>
    call(`/v1/admin/model-providers/${encodeURIComponent(id)}`, { method: "PATCH", body }),
  deleteModelProvider: (id) =>
    call(`/v1/admin/model-providers/${encodeURIComponent(id)}`, { method: "DELETE" }),

  getRuntime: (agentId) => call(`/v1/admin/agents/${encodeURIComponent(agentId)}/coding-runtime`),
  saveRuntime: (agentId, body) =>
    call(`/v1/admin/agents/${encodeURIComponent(agentId)}/coding-runtime`, { method: "PATCH", body }),
  removeRuntime: (agentId) =>
    call(`/v1/admin/agents/${encodeURIComponent(agentId)}/coding-runtime`, { method: "DELETE" }),
};

export { errorText as adminErrorText, readJson };
