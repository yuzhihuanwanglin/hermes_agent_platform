import { PAGE, TONE } from "../ui.jsx";

export function ListEditor({ label, items, onChange, placeholder, addLabel }) {
  const list = Array.isArray(items) ? items : [];
  function setItem(index, value) {
    const next = [...list];
    next[index] = value;
    onChange(next);
  }
  function moveItem(index, delta) {
    const target = index + delta;
    if (target < 0 || target >= list.length) return;
    const next = [...list];
    const [row] = next.splice(index, 1);
    next.splice(target, 0, row);
    onChange(next);
  }
  return (
    <div style={{ display: "grid", gap: 8 }}>
      {list.length === 0 && (
        <small style={{ color: TONE.muted }}>当前 0 项：下方按钮可新增；保持 0 项的含义见上面的说明。</small>
      )}
      {list.map((value, index) => (
        <div key={`${label}-${index}`} style={PAGE.twoCol}>
          <input
            value={value}
            placeholder={placeholder}
            aria-label={`${label}第 ${index + 1} 项`}
            onChange={(event) => setItem(index, event.target.value)}
          />
          <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
            <button type="button" onClick={() => moveItem(index, -1)} disabled={index === 0}>
              上移
            </button>
            <button type="button" onClick={() => moveItem(index, 1)} disabled={index === list.length - 1}>
              下移
            </button>
            <button type="button" onClick={() => onChange(list.filter((_, i) => i !== index))}>删除本项</button>
          </div>
        </div>
      ))}
      <div>
        <button type="button" onClick={() => onChange([...list, ""])}>
          {addLabel}
        </button>
      </div>
    </div>
  );
}
