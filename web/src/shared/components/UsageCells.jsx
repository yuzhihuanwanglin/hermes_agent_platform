import { PAGE, TONE } from "../ui.jsx";

export const USAGE_PERIOD_LABELS = {
  day: "自然日（本机时区零点到次日零点）",
  month: "自然月（本月一号零点到下月一号零点）",
};

export const USAGE_LABELS = {
  product_name: "产品",
  currency: "币种",
  tenant_name: "租户",
  calls: "调用数",
  input_tokens: "输入词元",
  output_tokens: "输出词元",
  total_tokens: "总词元",
  priced_calls: "已定价调用",
  cost_minor_units: "金额",
  calls_without_cost: "未记账调用",
  tokens_without_cost: "未记账词元",
  avg_latency_ms: "平均耗时",
  p50_latency_ms: "中位耗时",
  p95_latency_ms: "95 分位耗时",
  fallback_attempts: "降级重试次数",
  calls_with_fallback: "发生降级的调用",
  answered_by_other_product: "由别的产品应答",
};

export const USAGE_HINTS = {
  product_name:
    "这一格归属的产品＝账行的记账产品（charged_product_id，网关没判定时回落到应答产品）；写「未列入名册」＝这笔调用没有任何产品条目覆盖。",
  currency: "该产品配置的计价币种。金额是最小货币单位，USD 下 1＝0.01 美元；产品已删除时币种为空，金额只剩数值。",
  tenant_name: "这一格用量归属的租户。",
  calls: "该窗口内 usage_events 的账行数：一次调用一行，同一笔调用的重试不另计。",
  input_tokens: "厂商上报的输入词元合计；厂商没报数时记 0，这不等于没有消耗。",
  output_tokens: "厂商上报的输出词元合计；口径同上。",
  total_tokens: "这一格全部账行的总词元之和，也是 /metrics 里 hermes_usage_tokens_total 的同一份来源。",
  priced_calls: "账行里已经算出金额的调用数。「调用数」减这一格＝未记账的笔数。",
  cost_minor_units: "只累加已定价的账行，单位是最小货币单位（配合「币种」读）。未定价的产品在这里是 0，不代表免费。",
  calls_without_cost:
    "金额没入账的调用数：产品没配单价，或厂商没报词元数。这一格不为 0 时，金额列读低是本页已声明的结果。",
  tokens_without_cost: "上面那些没记账的调用消耗的词元合计，用来说明金额列少算了多少流量。",
  avg_latency_ms: "这一格全部调用耗时的算术平均，单位毫秒。",
  p50_latency_ms: "把这一格的耗时排序后取第 50% 位置的那一次真实读数（最近秩，不做插值）。",
  p95_latency_ms: "同上取 95% 位置：这一格里 95% 的调用不比这个数更慢。",
  fallback_attempts:
    "同一笔调用额外拨了几次别家厂商（每行的 attempt_count 减 1 后求和）。一次降级只让这一格加 1，「调用数」不变。",
  calls_with_fallback: "「调用数」里发生过降级应答的有几笔。",
  answered_by_other_product:
    "应答产品的记账对象与本格不一致的账行数：配额扣在请求的那家、账记在应答的那家时，差额在这里显形。",
};

export function usageCellTitle(cell) {
  return [cell.product_name || "未列入名册的调用", cell.tenant_name || "租户已删除或未知"].join(" · ");
}

const HIDDEN_KEYS = ["product_id", "tenant_id"];
const NAME_KEYS = ["product_name", "tenant_name", "currency"];
const MONEY_KEY = "cost_minor_units";

function usageValue(key, cell, mixed) {
  const value = cell[key];
  if (key === MONEY_KEY) {
    if (mixed) return `${value}（跨产品相加，各按其币种的最小单位）`;
    return `${value} ${cell.currency || "（币种未知）"}`;
  }
  if (key.endsWith("_ms")) return `${value} 毫秒`;
  if (value === null || value === undefined || value === "") return "—";
  return String(value);
}

function CellList({ cell, mixed }) {
  return (
    <dl style={{ ...PAGE.dl, fontWeight: mixed ? 600 : 400 }}>
      {Object.keys(cell)
        .filter((key) => !HIDDEN_KEYS.includes(key) && !(mixed && NAME_KEYS.includes(key)))
        .map((key) => (
          <div key={key} style={{ display: "contents" }}>
            <dt style={{ color: TONE.muted }}>{USAGE_LABELS[key] || key}</dt>
            <dd style={{ margin: 0, wordBreak: "break-word" }}>
              {usageValue(key, cell, mixed)}
              {USAGE_HINTS[key] && <div style={{ color: TONE.faint, fontSize: 12 }}>{USAGE_HINTS[key]}</div>}
            </dd>
          </div>
        ))}
    </dl>
  );
}

/** 一整个用量窗口：合计格在前，其余按「产品 × 租户」逐格。管理员看板与租户自查共用这一份渲染。 */
export function UsageWindow({ board, totalsLabel = "合计（本窗口全部格）", emptyText }) {
  if (!board) return null;
  return (
    <>
      {board.cells.length === 0 && (
        <p style={{ color: TONE.muted }}>
          {emptyText ||
            "这一窗口内 0 格＝usage_events 里这段时间没有已落账的调用。0 格不代表网关关闭或配额未生效，只代表没有账行。"}
        </p>
      )}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit,minmax(min(100%,300px),1fr))",
          gap: 16,
          marginTop: 12,
        }}
      >
        <article style={{ ...PAGE.card, background: "var(--surface-sunk)" }}>
          <strong>{totalsLabel}</strong>
          <CellList cell={board.totals} mixed />
        </article>
        {board.cells.map((cell) => (
          <article key={`${cell.product_id || "unlisted"}-${cell.tenant_id}`} style={PAGE.card}>
            <strong>{usageCellTitle(cell)}</strong>
            <CellList cell={cell} />
          </article>
        ))}
      </div>
    </>
  );
}
