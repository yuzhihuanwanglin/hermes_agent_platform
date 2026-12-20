/**
 * 共享视觉基元：颜色与间距一律引用 styles.css 里的设计令牌（var(--x)），
 * 这样同一个规则只有一个家；组件里只写结构与例外。
 */
export const TONE = {
  ink: "var(--ink)",
  inkSoft: "var(--ink-soft)",
  muted: "var(--muted)",
  faint: "var(--faint)",
  danger: "var(--danger)",
  ok: "var(--ok)",
  warn: "var(--warn)",
  accent: "var(--accent)",
  line: "var(--line)",
  lineSoft: "var(--line-soft)",
  surface: "var(--surface)",
  sunk: "var(--surface-sunk)",
};

export const PAGE = {
  main: { maxWidth: 1240, margin: "0 auto", padding: "0 24px 72px" },
  section: {
    scrollMarginTop: 92,
    background: TONE.surface,
    border: "1px solid var(--line)",
    borderRadius: "var(--radius)",
    padding: 22,
    marginTop: 22,
    boxShadow: "var(--shadow-1)",
  },
  card: {
    background: "var(--surface-sunk)",
    border: "1px solid var(--line-soft)",
    borderRadius: 11,
    padding: 16,
  },
  cardDanger: {
    background: "var(--danger-soft)",
    border: "1px solid #f0c4bf",
    borderRadius: 11,
    padding: 16,
    marginBottom: 16,
  },
  cardOk: {
    background: "#f1f7f1",
    border: "1px solid #cfe3d0",
    borderRadius: 11,
    padding: 16,
    marginBottom: 16,
  },
  row: { display: "flex", flexWrap: "wrap", gap: 10 },
  rowBaseline: { display: "flex", flexWrap: "wrap", gap: 10, alignItems: "baseline", marginBottom: 8 },
  labelBlock: { display: "grid", gap: 6, marginBottom: 14, fontSize: 13.5, color: TONE.inkSoft },
  twoCol: { display: "grid", gridTemplateColumns: "minmax(0,1fr) auto", gap: 10, alignItems: "center" },
  dl: {
    display: "grid",
    gridTemplateColumns: "minmax(104px, 32%) minmax(0, 1fr)",
    gap: "0 18px",
    fontSize: 14,
    margin: "6px 0 0",
  },
  keyBox: {
    display: "block",
    padding: "10px 12px",
    background: "var(--surface)",
    border: "1px solid var(--line)",
    borderRadius: 8,
    fontFamily: "var(--font-num)",
    fontSize: 13,
    wordBreak: "break-all",
    userSelect: "all",
  },
  /** 数字与标识符：等宽＋表格数字，账行才能竖着对齐读 */
  num: { fontFamily: "var(--font-num)", fontVariantNumeric: "tabular-nums" },
};

export function Muted({ children, style }) {
  return (
    <p style={{ color: TONE.muted, ...style }}>
      {children}
    </p>
  );
}

export function Hint({ children, style }) {
  return (
    <small style={{ display: "block", marginTop: 2, color: TONE.muted, ...style }}>{children}</small>
  );
}

export function ErrorLine({ children }) {
  if (!children) return null;
  return (
    <p
      role="alert"
      style={{
        color: "var(--danger)",
        background: "var(--danger-soft)",
        border: "1px solid #f0c4bf",
        borderLeft: "3px solid var(--danger)",
        borderRadius: 9,
        padding: "9px 12px",
      }}
    >
      {children}
    </p>
  );
}

export function StatusLine({ children, tone }) {
  if (!children) return null;
  return (
    <p
      role="status"
      style={{
        color: tone || "var(--ink-soft)",
        background: tone ? undefined : "var(--accent-soft)",
        borderLeft: `3px solid ${tone || "var(--accent)"}`,
        borderRadius: 9,
        padding: "9px 12px",
      }}
    >
      {children}
    </p>
  );
}

/** 状态胶囊：读数、判定、启停这类短标签统一走这里，不再各处自拼颜色。 */
export function Chip({ children, tone = "neutral", title }) {
  const palette = {
    neutral: { fg: TONE.muted, bg: "var(--surface)", bd: TONE.line },
    accent: { fg: "var(--accent-ink)", bg: "var(--accent-soft)", bd: "#cfe2e2" },
    ok: { fg: "var(--ok)", bg: "#f1f7f1", bd: "#cfe3d0" },
    warn: { fg: "var(--warn)", bg: "#fdf6ec", bd: "#ecd9bb" },
    danger: { fg: "var(--danger)", bg: "var(--danger-soft)", bd: "#f0c4bf" },
  };
  const c = palette[tone] || palette.neutral;
  return (
    <span
      className="chip"
      title={title}
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 6,
        color: c.fg,
        background: c.bg,
        border: `1px solid ${c.bd}`,
        borderRadius: 999,
        padding: "1px 10px",
        fontSize: 12.5,
        lineHeight: 1.7,
      }}
    >
      {children}
    </span>
  );
}

export function SectionTitle({ title, intro, meta }) {
  return (
    <>
      {/* 标题左侧的青色短标由 styles.css 的 h2::before 提供，这里不再重复画一遍 */}
      <h2 style={{ flexWrap: "wrap", gap: 8 }}>
        <span style={{ marginRight: "auto" }}>{title}</span>
        {meta}
      </h2>
      {intro && <Muted style={{ marginTop: 0 }}>{intro}</Muted>}
    </>
  );
}
