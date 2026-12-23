import { errorText, send } from "./http.js";

// 匿名目录接口：本模块不带凭据，也不读写 sessionStorage 的任何键。
export async function fetchCatalog() {
  const response = await send("/v1/marketplace/catalog");
  if (!response.ok) {
    const failure = new Error(await errorText(response, "读取模型广场目录"));
    // 带上状态码＝「后端答了，只是这一答不是 2xx」，页面据此和「连不上」分开表达。
    failure.httpStatus = response.status;
    throw failure;
  }
  return response.json();
}
