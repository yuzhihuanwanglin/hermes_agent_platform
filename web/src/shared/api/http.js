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
  return fetch(apiUrl(path), init);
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
  return detail || `${action}失败（HTTP ${response.status}）`;
}
