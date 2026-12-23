import { useCallback, useEffect, useState } from "react";
import { fetchCatalog } from "../shared/api/marketplace.js";
import { API_BASE } from "../shared/api/http.js";
import { ErrorLine, Hint, Muted, PAGE, StatusLine, TONE } from "../shared/ui.jsx";

const GRID = {
  display: "grid",
  gridTemplateColumns: "repeat(auto-fill, minmax(min(100%, 300px), 1fr))",
  gap: 16,
};

function formatTokens(value) {
  if (value === null || value === undefined) return null;
  return Number(value).toLocaleString("zh-CN");
}

// 只有确定「1 主币＝100 最小单位」的币种才折算，其余按原值显示，不猜口径。
const MINOR_PER_UNIT = { USD: { name: "美元", per: 100 }, CNY: { name: "人民币", per: 100 } };

function priceHint(amount, currency) {
  const info = MINOR_PER_UNIT[currency];
  if (!info) return `币种 ${currency || "未标注"}：按最小货币单位原值显示，本页不假设它的进位关系。`;
  return `${info.name}（${currency}）按最小货币单位计：100 个单位＝1 ${info.name}，故 ${amount} 即 ${(amount / info.per).toFixed(2)} ${info.name}。`;
}

// 空值＝「未定价」，0＝「免费」，两者分开直出，绝不合并。
function priceCell(label, amount, currency, priceUnit) {
  const unit = formatTokens(priceUnit) || "未标注";
  if (amount === null || amount === undefined) {
    return (
      <div>
        {label}：<b>未定价</b>
        <Hint>该方向单价未登记，不等于免费，实际用量按未定价处理。</Hint>
      </div>
    );
  }
  if (amount === 0) {
    return (
      <div>
        {label}：<b style={{ color: TONE.ok }}>0 {currency}</b>／每 {unit} 词元
        <Hint>该方向登记为 0，表示这一方向不计费。</Hint>
      </div>
    );
  }
  return (
    <div>
      {label}：<b>{amount}</b> {currency} 最小货币单位／每 {unit} 词元
      <Hint>{priceHint(amount, currency)}</Hint>
    </div>
  );
}

export default function Marketplace() {
  const [entries, setEntries] = useState([]);
  const [rule, setRule] = useState("");
  const [showRule, setShowRule] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const payload = await fetchCatalog();
      setEntries(Array.isArray(payload.data) ? payload.data : []);
      setRule(payload.visibility_rule || "");
    } catch (requestError) {
      setEntries([]);
      setRule("");
      setError(
        requestError.httpStatus
          ? `目录接口有响应，但这次读取被拒（HTTP ${requestError.httpStatus}）：${requestError.message || "后端未回原因文本"}。` +
            "这说明后端在跑、跨域也通，只是这一次没给目录；请按上面的原因处理，不必去查后端是否启动。"
          : `未能读取目录：后端 ${API_BASE} 无响应，或浏览器跨域被拒（原始信息：${requestError.message || "未知错误"}）。` +
            "请确认接口已启动，且该前端地址在后端允许的跨域来源里。",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <main style={PAGE.main}>
      <h1>模型广场</h1>
      <p style={{ color: TONE.muted, marginTop: 0 }}>
        面向所有访问者的只读目录：不需要任何 API Key（应用程序接口密钥），也不显示厂商内部信息。
        本页没有下单、申请或改价入口。
      </p>
      {!error && (
        <StatusLine>
          {loading ? "正在读取目录…" : `读到 ${entries.length} 条已上架产品。`}
          {!loading && entries.length > 0 && " 下面每条都同时满足「产品已启用＋厂商已启用＋已发布给全体租户」三道条件。"}
        </StatusLine>
      )}
      <ErrorLine>{error}</ErrorLine>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center", margin: "8px 0 20px" }}>
        <button type="button" onClick={load} disabled={loading} style={{ padding: "8px 16px" }}>
          重新读取目录
        </button>
        <Hint>后端地址 {API_BASE}；上架条件见上方中文说明。</Hint>
        {rule && (
          <button
            type="button"
            onClick={() => setShowRule((prev) => !prev)}
            style={{ padding: "4px 10px", fontSize: 13 }}
          >
            {showRule ? "收起接口原文" : "看接口原文"}
          </button>
        )}
      </div>
      {showRule && <Hint>接口原文（后端英文串，仅供对账）：{rule}</Hint>}

      {!loading && !error && entries.length === 0 && (
        <div style={PAGE.card}>
          <b>目录为空</b>
          <Muted>
            当前没有任何产品同时满足上架条件。产品需要在管理员侧登记并发布给全体租户后才会出现在这里。
          </Muted>
        </div>
      )}

      <div style={GRID}>
        {entries.map((entry) => (
          <article key={entry.id} style={PAGE.card}>
            <h3 style={{ margin: "0 0 4px" }}>{entry.display_name || "（未填展示名）"}</h3>
            <p style={{ color: TONE.muted, marginTop: 0, fontSize: 13 }}>
              分类：{entry.category || "未分类"}｜型号标识：{entry.model_name || "未标注"}
            </p>
            {entry.summary && <p style={{ fontSize: 14 }}>{entry.summary}</p>}
            <dl style={PAGE.dl}>
              <div style={{ display: "contents" }}>
                <dt style={{ color: TONE.muted }}>上下文窗口</dt>
                <dd style={{ margin: 0 }}>
                  {entry.context_window ? `${formatTokens(entry.context_window)} 词元` : "未标注"}
                  <div style={{ color: TONE.faint, fontSize: 12 }}>模型单次请求可容纳的最大长度，含输入与输出。</div>
                </dd>
              </div>
            </dl>
            <div style={{ display: "grid", gap: 6, fontSize: 14 }}>
              {priceCell("输入价", entry.input_unit_price, entry.currency, entry.price_unit)}
              {priceCell("输出价", entry.output_unit_price, entry.currency, entry.price_unit)}
            </div>
          </article>
        ))}
      </div>
    </main>
  );
}
