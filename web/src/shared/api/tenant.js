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

export const TENANT_KEY_MISSING_MESSAGE =
  "这一节没有发送任何请求：页面里还没有租户 API Key。空着发出去只会让后端把这台机器记成一次失败认证，攒够上限就整档限流，所以在页面就拦下。请填入 Key 后点上方的「读取我的 Agent」。";

function call(path, options) {
  const token = readTenantKey();
  if (!token) return Promise.reject(new Error(TENANT_KEY_MISSING_MESSAGE));
  return send(path, { ...options, token });
}

export const tenantApi = {
  listAgents: () => call("/v1/agents"),
  // 服务商与型号候选项与其他 /v1 接口同样要租户密钥（2026-12-23 起不再匿名可读）
  listProviderOptions: () => call("/v1/agents/model-providers"),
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
  // 本租户自己的用量读数：窗口由 period 选，租户身份只从这把 Key 判
  myUsage: (period) => call(`/v1/marketplace/usage?period=${encodeURIComponent(period)}`),
};

export { errorText as tenantErrorText, readJson };
