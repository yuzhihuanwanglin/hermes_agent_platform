import { useEffect, useRef, useState } from "react";
import { API_BASE } from "../api/http.js";
import { requestStats, subscribeRequests } from "../telemetry.js";
import { Chip, PAGE, TONE } from "../ui.jsx";

function clockLabel(ms) {
  if (!ms) return "—";
  return new Date(ms).toLocaleTimeString("zh-CN", { hour12: false });
}

/** 只取前 6 位与长度，绝不把整把 Key 画到页面上。 */
function fingerprint(value) {
  if (!value) return null;
  return `${value.slice(0, 6)}…（共 ${value.length} 位）`;
}

function StatusBar({ identityLabel, keyValue, ready }) {
  const [stats, setStats] = useState(() => requestStats());
  useEffect(() => subscribeRequests(setStats), []);
  const lastRejected = stats.lastStatus === 401 || stats.lastStatus === 403;
  return (
    <div className="statusbar" role="group" aria-label="本页运行状态">
      <span className="statusbar-dot" data-state={ready ? "ready" : "idle"} aria-hidden="true" />
      <Chip tone="neutral" title="页面请求实际发往的后端地址，构建期内联，改它要重新构建">
        后端 {API_BASE}
      </Chip>
      <Chip
        tone={keyValue ? "accent" : "warn"}
        title={`${identityLabel}只存在本页的 sessionStorage 里；这里只显示指纹，不显示原文`}
      >
        {keyValue ? `${identityLabel}指纹 ${fingerprint(keyValue)}` : `${identityLabel}未填入`}
      </Chip>
      <Chip
        tone={stats.total === 0 ? "neutral" : lastRejected ? "danger" : "ok"}
        title="最近一枚经本页发出的接口请求：路径、响应码、完成时刻（本机时区）"
      >
        最近请求 {stats.lastPath || "—"} → {stats.lastStatus === null ? "无响应" : `HTTP ${stats.lastStatus}`}（
        {clockLabel(stats.lastAt)}）
      </Chip>
      <Chip
        tone={stats.rejected ? "warn" : "neutral"}
        title="成功数／总数；被拒数只统计 401 与 403，它同时会计入后端的失败认证频控"
      >
        本次页面共 {stats.total} 枚，成功 {stats.ok} 枚，认证被拒 {stats.rejected} 枚
      </Chip>
    </div>
  );
}

/**
 * 节次导航轨：小节是随凭据状态挂载／卸载的，所以不写死清单，
 * 而是观察内容区里真实存在的 section＋h2，读到几节就列几节。
 */
function SectionRail({ contentRef, ready }) {
  const [items, setItems] = useState([]);
  const [active, setActive] = useState("");

  useEffect(() => {
    const root = contentRef.current;
    if (!root) return undefined;
    const collect = () => {
      const sections = Array.from(root.querySelectorAll("section"));
      const taken = new Set(sections.map((sec) => sec.dataset.railId).filter(Boolean));
      const next = [];
      sections.forEach((sec, index) => {
        const heading = sec.querySelector("h2");
        const label = (heading ? heading.innerText : "").replace(/\s+/g, " ").trim();
        if (!label) return;
        // 小节会随凭据状态整批换人，锚点只能第一次见到时定名并钉在元素上；
        // 按序号现取会让新挂载的小节撞上旧小节留下的同名 id。
        if (!sec.dataset.railId) {
          let id = `sec-${index + 1}`;
          while (taken.has(id)) id = `${id}-x`;
          sec.dataset.railId = id;
          sec.id = id;
        }
        taken.add(sec.dataset.railId);
        next.push({ id: sec.dataset.railId, label });
      });
      setItems((prev) =>
        prev.length === next.length && prev.every((p, i) => p.id === next[i].id && p.label === next[i].label)
          ? prev
          : next,
      );
    };
    collect();
    const observer = new MutationObserver(collect);
    observer.observe(root, { childList: true, subtree: true, characterData: true });
    return () => observer.disconnect();
  }, [contentRef, ready]);

  useEffect(() => {
    if (!items.length) return undefined;
    const seen = new Map();
    const spy = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => seen.set(entry.target.id, entry.isIntersecting ? entry.intersectionRatio : 0));
        let best = "";
        let bestRatio = 0;
        seen.forEach((ratio, id) => {
          if (ratio > bestRatio) {
            bestRatio = ratio;
            best = id;
          }
        });
        if (best) setActive(best);
      },
      { rootMargin: "-96px 0px -55% 0px", threshold: [0, 0.25, 0.6, 1] },
    );
    items.forEach((item) => {
      const el = document.getElementById(item.id);
      if (el) spy.observe(el);
    });
    return () => spy.disconnect();
  }, [items]);

  if (items.length < 3) return null;

  return (
    <nav className="rail" aria-label="页面小节导航">
      <p className="rail-title">本页小节</p>
      <ol className="rail-list">
        {items.map((item) => (
          <li key={item.id}>
            <a
              href={`#${item.id}`}
              data-active={item.id === active}
              onClick={(event) => {
                event.preventDefault();
                const el = document.getElementById(item.id);
                if (el) {
                  el.scrollIntoView({ behavior: "smooth", block: "start" });
                  setActive(item.id);
                }
              }}
            >
              {item.label}
            </a>
          </li>
        ))}
      </ol>
      <p className="rail-note">点标题跳到该节；高亮随滚动位置变化。</p>
    </nav>
  );
}

export function KeyBar({ value, onChange, onSubmit, submitLabel, placeholder, hint, error, savedValue }) {
  const [reveal, setReveal] = useState(false);
  return (
    <form onSubmit={onSubmit} className="keybar">
      <label className="keybar-field">
        <span className="keybar-label">{placeholder}</span>
        <input
          type={reveal ? "text" : "password"}
          autoComplete="off"
          value={value}
          onChange={(event) => onChange(event.target.value)}
          placeholder={`粘贴${placeholder}`}
          aria-label={placeholder}
          required
        />
      </label>
      <button type="submit" data-tone="primary">
        {submitLabel}
      </button>
      <button type="button" data-tone="ghost" onClick={() => setReveal((prev) => !prev)}>
        {reveal ? "隐藏明文" : "显示明文"}
      </button>
      {savedValue && (
        <Chip tone="accent" title="本页当前正在使用这把凭据读取数据；只显示前 6 位与长度">
          已载入 · 指纹 {fingerprint(savedValue)}
        </Chip>
      )}
      {error && (
        <p className="keybar-error" role="alert">
          {error}
        </p>
      )}
      {hint && <div className="keybar-hint">{hint}</div>}
    </form>
  );
}

/**
 * 模块导航：整页只挂载选中的那一个模块。
 * 实心点＝本页正在读取的模块，空心＝未挂载（不发请求）。
 */
function ModuleNav({ modules, active, onSelect, ready }) {
  const listRef = useRef(null);

  // 窄屏时模块条横向滚动，选中的行可能落在可见区外；选中与视口变化后都把它滚进来。
  useEffect(() => {
    const sync = () => {
      const list = listRef.current;
      const el = list && list.querySelector('[data-active="true"]');
      if (!list || !el) return;
      const r = el.getBoundingClientRect();
      const lr = list.getBoundingClientRect();
      if (r.left < lr.left || r.right > lr.right) {
        list.scrollBy({ left: r.left - lr.left, behavior: "smooth" });
      }
    };
    sync();
    window.addEventListener("resize", sync);
    return () => window.removeEventListener("resize", sync);
  }, [active]);

  return (
    <nav className="modnav" aria-label="模块导航">
      <p className="modnav-title">模块</p>
      <ol className="modnav-list" ref={listRef}>
        {modules.map((item) => (
          <li key={item.key}>
            <button
              type="button"
              className="modnav-item"
              data-active={item.key === active}
              title={item.desc}
              aria-current={item.key === active ? "true" : undefined}
              onClick={() => onSelect(item.key)}
            >
              <span
                className="modnav-dot"
                data-state={item.key === active && ready ? "live" : "off"}
                aria-hidden="true"
              />
              {item.label}
            </button>
          </li>
        ))}
      </ol>
      <p className="modnav-note">
        {ready
          ? "实心点＝本页正在读取的模块；未选中的模块不挂载，也不会向后端发出请求。"
          : "空心点＝该模块尚未挂载；填好凭据并选中后才会读取。"}
      </p>
    </nav>
  );
}

export function PageShell({
  title,
  audience,
  identityLabel,
  keyValue,
  modules,
  activeModule,
  onSelectModule,
  toolbar,
  children,
}) {
  const contentRef = useRef(null);
  const moduleMode = Array.isArray(modules) && modules.length > 0;
  return (
    <main style={PAGE.main}>
      <header className="masthead">
        <h1>{title}</h1>
        <p className="masthead-audience">{audience}</p>
      </header>
      <StatusBar identityLabel={identityLabel} keyValue={keyValue} ready={Boolean(keyValue)} />
      {toolbar}
      <div className="shell" data-nav={moduleMode ? "module" : "section"}>
        {moduleMode ? (
          <ModuleNav modules={modules} active={activeModule} onSelect={onSelectModule} ready={Boolean(keyValue)} />
        ) : (
          <SectionRail contentRef={contentRef} ready={Boolean(keyValue)} />
        )}
        <div className="shell-content" ref={contentRef}>
          {children}
        </div>
      </div>
      <footer style={{ color: TONE.faint, fontSize: 12.5, marginTop: 28 }}>
        本页所有读数都来自上面状态条里的后端地址；接口原文不在此页保存。
      </footer>
    </main>
  );
}
