import { errorText, readJson, send } from "./http.js";

const STORAGE_KEY = "tenant_key";

export function readTenantKey() {
  try {
    return sessionStorage.getItem(STORAGE_KEY) || "";
  } catch (error) {
    return "";
  }
}

export function writeTenantKey(value) {
  try {
    if (value) sessionStorage.setItem(STORAGE_KEY, value);
    else sessionStorage.removeItem(STORAGE_KEY);
  } catch (error) {
    /* 隐私模式下 sessionStorage 不可用：凭据只留在页面内存里 */
  }
}

export function clearTenantKey() {
  writeTenantKey("");
}

function call(path, options) {
  return send(path, { ...options, token: readTenantKey() });
}

export const tenantApi = {
  listAgents: () => call("/v1/agents"),
  // 服务商与型号候选项是公开目录，不需要任何凭据
  listProviderOptions: () => send("/v1/agents/model-providers"),
  getModelProvider: (agentId) => call(`/v1/agents/${encodeURIComponent(agentId)}/model-provider`),
  saveModelProvider: (agentId, body) =>
    call(`/v1/agents/${encodeURIComponent(agentId)}/model-provider`, { method: "PUT", body }),

  listMemory: (agentId) => call(`/v1/memory?agent_id=${encodeURIComponent(agentId)}`),
  addMemory: (body) => call("/v1/memory", { method: "POST", body }),
  deleteMemory: (memoryId) => call(`/v1/memory/${encodeURIComponent(memoryId)}`, { method: "DELETE" }),

  // 广场：可见范围由后端按本租户的凭据判定，页面不传租户标识
  listOfferings: () => call("/v1/marketplace/offerings"),
  listSubscriptions: () => call("/v1/marketplace/subscriptions"),
  createSubscription: (body) => call("/v1/marketplace/subscriptions", { method: "POST", body }),
};

export { errorText as tenantErrorText, readJson };
