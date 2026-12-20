import { recordRequest } from "../telemetry.js";

const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

export { API_BASE };

export function apiUrl(path) {
  return `${API_BASE}${path}`;
}

export async function send(path, { method = "GET", token, body, headers = {} } = {}) {
  const init = { method, headers: { ...headers } };
  if (token) init.headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  try {
    const response = await fetch(apiUrl(path), init);
    recordRequest(path, response.status);
    return response;
  } catch (networkError) {
    recordRequest(path, 0);
    throw networkError;
  }
}

export async function readJson(response) {
  return response.json().catch(() => ({}));
}

export async function errorText(response, action) {
  let detail = "";
  try {
    const body = await response.json();
    if (typeof body?.detail === "string") detail = body.detail;
  } catch (error) {
    detail = "";
  }
  if (response.status === 401) return `${action}未授权（HTTP 401）：Key 无效或不属于本页面所需的身份`;
  if (response.status === 403) {
    return detail || "该 Key 没有这一层的访问权限（HTTP 403）：管理员层与租户层接口互不通用";
  }
  if (response.status === 429) return throttleText(action, response, detail);
  return detail || `${action}失败（HTTP ${response.status}）`;
}

/** 429 只说明「这一刻这台机器被频控」，与密钥是否有效无关；文案不得再把你说成密钥错了。 */
function throttleText(action, response, detail) {
  const wait = retrySeconds(response, detail);
  const cause = /rejected (admin|tenant) API keys from this client address/i.test(detail)
    ? "成因＝这台机器在统计窗口内被拒绝的认证次数达到上限（上限与窗口都是部署参数，管理员档默认 10 次、租户档默认 30 次、窗口默认 60 秒）。"
    : detail
      ? `成因见后端原文：${detail}`
      : "成因＝这台机器或这个对象的请求量超过了后端设定的窗口额度。";
  const recover = wait
    ? `按后端给出的口径，约 ${wait} 秒后重新点「刷新」即可，密钥本身不用改动。`
    : "等这个统计窗口滑走后再点「刷新」即可，密钥本身不用改动。";
  return `${action}被限流（HTTP 429）：这不是密钥无效或未授权，同一把 Key 在窗口滑走后照常可用。${cause}${recover}${
    detail && !cause.startsWith("成因见后端原文") ? ` 后端原文：${detail}` : ""
  }`;
}

/** Retry-After（建议重试间隔）响应头跨源读不到，因此优先读它、读不到再从后端正文里取秒数。 */
function retrySeconds(response, detail) {
  const header = Number(response.headers.get("Retry-After"));
  if (Number.isFinite(header) && header > 0) return Math.ceil(header);
  const fromBody = (detail || "").match(/Retry in (\d+)s/i);
  if (fromBody) return Number(fromBody[1]);
  return 0;
}
