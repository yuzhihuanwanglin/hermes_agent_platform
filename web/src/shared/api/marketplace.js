import { errorText, send } from "./http.js";

// 匿名目录接口：本模块不带凭据，也不读写 sessionStorage 的任何键。
export async function fetchCatalog() {
  const response = await send("/v1/marketplace/catalog");
  if (!response.ok) throw new Error(await errorText(response, "读取模型广场目录"));
  return response.json();
}
