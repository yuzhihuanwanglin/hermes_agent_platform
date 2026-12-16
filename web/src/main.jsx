import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";

const api = import.meta.env.VITE_API_URL || "http://localhost:8000";

function App() {
  const [key, setKey] = useState(localStorage.getItem("hermes-admin-key") || "");
  const [overview, setOverview] = useState(null);
  const [error, setError] = useState("");

  async function load() {
    setError("");
    localStorage.setItem("hermes-admin-key", key);
    const response = await fetch(`${api}/v1/admin/overview`, {
      headers: { Authorization: `Bearer ${key}` },
    });
    if (!response.ok) {
      setOverview(null);
      setError("管理员 Key 无效");
      return;
    }
    setOverview(await response.json());
  }

  useEffect(() => {
    if (key) load();
  }, []);

  return (
    <main style={{ maxWidth: 960, margin: "40px auto", fontFamily: "system-ui", padding: "0 20px" }}>
      <h1>Hermes 运营后台</h1>
      <div style={{ display: "flex", gap: 8, marginBottom: 24 }}>
        <input
          type="password"
          value={key}
          onChange={(event) => setKey(event.target.value)}
          placeholder="管理员 API Key"
          style={{ flex: 1, padding: 10 }}
        />
        <button onClick={load} style={{ padding: "10px 18px" }}>查询</button>
      </div>
      {error && <p style={{ color: "#b91c1c" }}>{error}</p>}
      {overview && (
        <section style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(180px,1fr))", gap: 16 }}>
          {Object.entries(overview).map(([label, value]) => (
            <article key={label} style={{ border: "1px solid #ddd", borderRadius: 10, padding: 20 }}>
              <div style={{ color: "#64748b" }}>{label}</div>
              <strong style={{ fontSize: 28 }}>{value}</strong>
            </article>
          ))}
        </section>
      )}
    </main>
  );
}

createRoot(document.getElementById("root")).render(<App />);
