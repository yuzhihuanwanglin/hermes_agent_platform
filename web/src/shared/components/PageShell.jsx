import { PAGE, TONE } from "../ui.jsx";

export function KeyBar({ value, onChange, onSubmit, submitLabel, placeholder, hint, error }) {
  return (
    <form
      onSubmit={onSubmit}
      style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 8, alignItems: "center" }}
    >
      <input
        type="password"
        autoComplete="off"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        aria-label={placeholder}
        required
        style={{ flex: 1, padding: 10 }}
      />
      <button type="submit" style={{ padding: "10px 18px" }}>
        {submitLabel}
      </button>
      {error && (
        <p style={{ color: TONE.danger, margin: 0, flexBasis: "100%" }} role="alert">
          {error}
        </p>
      )}
      {hint && <div style={{ flexBasis: "100%", color: TONE.muted, fontSize: 13 }}>{hint}</div>}
    </form>
  );
}

export function PageShell({ title, audience, identityLabel, children }) {
  return (
    <main style={PAGE.main}>
      <h1>{title}</h1>
      <p style={{ color: TONE.muted, marginTop: 0 }}>
        {audience} 身份凭据：{identityLabel}，只保存在本页的 sessionStorage 键里，另一个入口读不到它。
      </p>
      {children}
    </main>
  );
}
