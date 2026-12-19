export const TONE = {
  muted: "#64748b",
  danger: "#b91c1c",
  ok: "#15803d",
  faint: "#94a3b8",
};

export const PAGE = {
  main: { maxWidth: 960, margin: "40px auto", fontFamily: "system-ui", padding: "0 20px" },
  section: { marginTop: 32, border: "1px solid #ddd", borderRadius: 10, padding: 20 },
  card: { border: "1px solid #e5e7eb", borderRadius: 10, padding: 16 },
  cardDanger: { border: `1px solid ${TONE.danger}`, borderRadius: 10, padding: 16, marginBottom: 16 },
  cardOk: { border: `1px solid ${TONE.ok}`, borderRadius: 10, padding: 16, marginBottom: 16 },
  row: { display: "flex", flexWrap: "wrap", gap: 8 },
  rowBaseline: { display: "flex", flexWrap: "wrap", gap: 8, alignItems: "baseline", marginBottom: 8 },
  labelBlock: { display: "grid", gap: 6, marginBottom: 12 },
  twoCol: { display: "grid", gridTemplateColumns: "minmax(0,1fr) auto", gap: 8, alignItems: "center" },
  dl: {
    display: "grid",
    gridTemplateColumns: "minmax(96px, 45%) minmax(0, 1fr)",
    gap: "4px 16px",
    fontSize: 14,
    margin: 0,
  },
  keyBox: {
    display: "block",
    padding: 10,
    background: "#f1f5f9",
    borderRadius: 6,
    wordBreak: "break-all",
    userSelect: "all",
  },
};

export function Muted({ children, style }) {
  return (
    <p style={{ color: TONE.muted, ...style }}>
      {children}
    </p>
  );
}

export function Hint({ children }) {
  return <small style={{ color: TONE.muted }}>{children}</small>;
}

export function ErrorLine({ children }) {
  if (!children) return null;
  return <p style={{ color: TONE.danger }}>{children}</p>;
}

export function StatusLine({ children, tone }) {
  if (!children) return null;
  return (
    <p role="status" style={tone ? { color: tone } : undefined}>
      {children}
    </p>
  );
}

export function SectionTitle({ title, intro }) {
  return (
    <>
      <h2>{title}</h2>
      {intro && <Muted>{intro}</Muted>}
    </>
  );
}
