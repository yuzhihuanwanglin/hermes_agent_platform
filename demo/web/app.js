"use strict";
/* Hermes × OpenCode 演示台逻辑。零依赖：只用 fetch、ReadableStream、crypto.subtle。 */

const K = ["api", "mock", "admin", "opw", "tname", "aname", "amodel", "ws", "ourl", "prompt"];
const S = Object.assign(
  { tenantId: "", tenantKey: "", agentId: "", taskId: "" },
  JSON.parse(localStorage.getItem("hapdemo") || "{}")
);
const save = () => localStorage.setItem("hapdemo", JSON.stringify(S));
const $ = (id) => document.getElementById(id);
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));

K.forEach((key) => {
  const el = $(key);
  if (!el) return;
  const boot = (window.HAPDEMO_BOOT || {})[key];
  if (!el.value && boot) el.value = boot;
  if (S[key]) el.value = S[key];
  el.addEventListener("change", () => { S[key] = el.value.trim(); save(); });
});
["tenantId", "tenantKey", "agentId"].forEach((key) => {
  if (!S[key]) return;
  const box = { tenantId: "o-tenant", tenantKey: "o-tenant", agentId: "o-agent" }[key];
  if (key === "agentId") $("o-agent").innerHTML = `已恢复上次的 Agent：<b>${esc(S.agentId)}</b>`;
  if (key === "tenantId") $("o-tenant").innerHTML = `已恢复上次的租户：<b>${esc(S.tenantId)}</b>`;
  void box;
});

function log(cls, text) {
  const box = $("log");
  if (box.firstChild && box.firstChild.textContent === "等待提交任务。") box.innerHTML = "";
  const stamp = new Date().toLocaleTimeString("zh-CN", { hour12: false });
  const line = document.createElement("div");
  line.className = cls;
  line.textContent = `[${stamp}] ${text}`;
  box.appendChild(line);
  box.scrollTop = box.scrollHeight;
}

function show(id, html) { $(id).innerHTML = html; }

/* Hermes 侧 app/opencode.py 用 httpx 的 auth=(user, password)，落到线上就是 Authorization: Basic <base64> */
const ocBasic = (pw) => ({ scheme: "Basic", token: btoa(`opencode:${pw}`) });

async function call(base, path, { method = "GET", body, token, scheme = "Bearer", raw } = {}) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers["Authorization"] = `${scheme} ${token}`;
  const res = await fetch(base + path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (raw) return res;
  const text = await res.text();
  let data = null;
  try { data = JSON.parse(text); } catch { data = text; }
  return { ok: res.ok, status: res.status, data };
}

/* ---------- 1. 探活 ---------- */
$("b-health").onclick = async () => {
  const api = $("api").value.trim(), mock = $("mock").value.trim(), pw = $("opw").value.trim();
  let out = "";
  try {
    const r = await call(api, "/health");
    out += `Hermes API ${r.status} ${JSON.stringify(r.data)}\n`;
  } catch (e) { out += `Hermes API 不可达：${e}\n`; }
  try {
    const st = await call(mock, "/__mock/state");
    out += `仿真 OpenCode ${st.status} 场景=${st.data.state.scenario} 已受理 prompt=${st.data.counters.prompts}\n`;
  } catch (e) { out += `仿真 OpenCode 不可达：${e}\n`; }
  if (pw) {
    try {
      const h = await call(mock, "/api/session?limit=1", ocBasic(pw));
      out += `带 Basic Auth 的健康检查（Hermes 用的就是这个）：${h.status}`;
    } catch (e) { out += `健康检查失败：${e}`; }
  } else {
    out += `（填 OpenCode 口令后才能复现 Hermes 的 Basic Auth 健康检查）`;
  }
  show("o-health", out);
};
$("b-mock").onclick = () => $("b-health").onclick();

/* ---------- 2. 建租户 ---------- */
$("b-tenant").onclick = async () => {
  // TenantCreate 要求调用方自带 api_key（16~128 字），服务端只存哈希、明文只回显这一次
  const supplied = "tk_" + (crypto.randomUUID ? crypto.randomUUID().replace(/-/g, "") : Date.now().toString(36).padEnd(32, "0"));
  const r = await call($("api").value.trim(), "/v1/admin/tenants", {
    method: "POST", token: $("admin").value.trim(),
    body: { name: $("tname").value.trim(), api_key: supplied, concurrency_limit: 2 },
  });
  if (!r.ok) return show("o-tenant", `失败 ${r.status}：${esc(JSON.stringify(r.data))}`);
  S.tenantId = r.data.id; S.tenantKey = r.data.api_key; save();
  show("o-tenant",
    `租户 id：<b>${esc(S.tenantId)}</b>\n并发上限 ${esc(r.data.concurrency_limit)}，状态 ${esc(r.data.status)}\n` +
    `api_key（此后接口只回哈希前缀，请立即用于第 3、5 步）：\n${esc(S.tenantKey)}`);
};

/* ---------- 3. 建 Agent ---------- */
$("b-agent").onclick = async () => {
  if (!S.tenantKey) return show("o-agent", "先做第 2 步：建 Agent 用的是租户 Key。");
  const r = await call($("api").value.trim(), "/v1/agents", {
    method: "POST", token: S.tenantKey,
    body: {
      name: $("aname").value.trim(), description: "演示 Hermes 与 OpenCode 的协同",
      model: $("amodel").value.trim(), memory_mode: "none", tools: [],
    },
  });
  if (!r.ok) return show("o-agent", `失败 ${r.status}：${esc(JSON.stringify(r.data))}`);
  S.agentId = r.data.id; save();
  show("o-agent", `Agent id：<b>${esc(S.agentId)}</b>\nmodel=${esc(r.data.model)} enabled=${esc(r.data.enabled)}\n` +
    `此刻 coding_workspace 与 opencode_base_url 仍为空——编程任务会被 409 挡住，见第 4 步。`);
};

/* ---------- 4. 绑定运行时 ---------- */
$("b-bind").onclick = async () => {
  if (!S.agentId) return show("o-bind", "先做第 3 步。");
  const r = await call($("api").value.trim(), `/v1/admin/agents/${S.agentId}/coding-runtime`, {
    method: "PATCH", token: $("admin").value.trim(),
    body: { workspace_path: $("ws").value.trim(), opencode_url: $("ourl").value.trim() },
  });
  if (!r.ok) {
    return show("o-bind", `绑定失败 ${r.status}：${esc(JSON.stringify(r.data))}\n` +
      `常见原因：工作目录不在容器 /workspace 下、主机名不在 OPENCODE_RUNTIME_HOSTS、该地址已被别的 Agent 占用。`);
  }
  show("o-bind", `已绑定 workspace_path=${esc(r.data.workspace_path)} opencode_url=${esc(r.data.opencode_url)}`);
  $("b-read").onclick();
};

$("b-read").onclick = async () => {
  if (!S.agentId) return show("o-bind", "先做第 3 步。");
  const r = await call($("api").value.trim(), `/v1/admin/agents/${S.agentId}/coding-runtime`, {
    token: $("admin").value.trim(),
  });
  if (!r.ok) return show("o-bind", `读取失败 ${r.status}：${esc(JSON.stringify(r.data))}`);
  const e = r.data.workspace_evidence || {};
  const cls = r.data.status === "healthy" ? "p-ok" : "p-bad";
  const ccls = e.consistency === "consistent" ? "p-ok" : "p-warn";
  show("o-bind",
    `status <span class="pill ${cls}">${esc(r.data.status)}</span> 一致性 <span class="pill ${ccls}">${esc(e.consistency)}</span>\n` +
    `Hermes 期望目录 ${esc(e.expected_session_directory)}\n` +
    `OpenCode 报告目录 ${esc(e.observed_session_directory ?? "（尚无会话）")}\n` +
    `服务器根目录 ${esc(e.observed_server_directory ?? "-")}｜${esc(e.consistency_detail)}\n` +
    `<span class="hint">上面这行是 observed_server_directory（GET /path 的 directory）。切上方「/path worktree=git」不会改变任何读数：` +
    `app/opencode.py:245 取回的 server_worktree 在整个读取链里没有任何使用点。</span>`);
};

/* ---------- 5. 提交任务 ---------- */
function taskBody() {
  return {
    agent_id: S.agentId,
    input: { prompt: $("prompt").value },
    route: $("route").value,
    mode: "async",
  };
}

$("b-submit").onclick = async () => {
  if (!S.agentId || !S.tenantKey) return log("ev-error", "先完成第 2、3 步。");
  $("log").innerHTML = "";
  if ($("mode").value === "stream") return streamTask();
  const key = S.idem || ("idem-" + Math.random().toString(36).slice(2, 10));
  S.idem = key;
  const res = await fetch($("api").value.trim() + "/v1/tasks", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${S.tenantKey}`, "Idempotency-Key": key },
    body: JSON.stringify(taskBody()),
  });
  const data = await res.json();
  S.taskId = data.id; save();
  log("ev-task", `异步受理 ${res.status} task_id=${data.id} status=${data.status}（Idempotency-Key=${key}）`);
  pollTask();
};

$("b-again").onclick = async () => {
  if (!S.idem) return log("ev-error", "还没有用过幂等键。");
  const res = await fetch($("api").value.trim() + "/v1/tasks", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${S.tenantKey}`, "Idempotency-Key": S.idem },
    body: JSON.stringify(taskBody()),
  });
  const data = await res.json();
  log("ev-raw", `同键重发 → ${res.status} task_id=${data.id}（与原任务 ${S.taskId} ${data.id === S.taskId ? "相同＝幂等生效" : "不同＝异常"}）`);
};

async function streamTask() {
  const res = await fetch($("api").value.trim() + "/v1/tasks/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${S.tenantKey}` },
    // /v1/tasks/stream 收的是同一个 TaskCreate：mode 只能是 sync|async（app/schemas.py:88），
    // 流式与否由端点决定，服务端在 app/routes/tasks.py:137 自己写死 mode="async"。
    body: JSON.stringify({ ...taskBody(), mode: "async" }),
  });
  if (!res.ok) {
    const t = await res.text();
    log("ev-error", `受理失败 ${res.status}：${t.slice(0, 300)}`);
    return;
  }
  log("ev-task", `流式连接已建立 ${res.status}，开始读取事件帧`);
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let at;
    while ((at = buf.indexOf("\n\n")) >= 0) {
      const frame = buf.slice(0, at); buf = buf.slice(at + 2);
      renderFrame(frame);
    }
  }
  log("ev-progress", "流已结束（服务端在终态或最长等待后关闭）");
  refreshTask();
}

function renderFrame(frame) {
  if (frame.startsWith(":")) return log("ev-progress", frame.trim());
  const ev = (frame.match(/^event:\s*(.+)$/m) || [])[1] || "data";
  const dataLines = frame.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trim());
  const data = dataLines.join("\n");
  if (ev === "token") {
    let text = data;
    try { text = JSON.parse(data); } catch { /* 原样显示 */ }
    return log("ev-token", `token ${JSON.stringify(text)}`);
  }
  if (ev === "task") { try { S.taskId = JSON.parse(data).task_id; save(); } catch { /* 忽略 */ } return log("ev-task", `task ${data}`); }
  if (ev === "result") { $("final").textContent = pretty(data); return log("ev-result", "result 已到达，见下方终态读数"); }
  if (ev === "error") return log("ev-error", `error ${data}`);
  if (data === "[DONE]") return log("ev-result", "[DONE]");
  log("ev-raw", `${ev} ${data.slice(0, 200)}`);
}

function pretty(raw) { try { return JSON.stringify(JSON.parse(raw), null, 1); } catch { return raw; } }

async function pollTask() {
  for (let i = 0; i < 40; i += 1) {
    await new Promise((r) => setTimeout(r, 1000));
    const r = await call($("api").value.trim(), `/v1/tasks/${S.taskId}`, { token: S.tenantKey });
    const t = r.data || {};
    log("ev-progress", `轮询 ${i + 1}s status=${t.status} progress=${t.progress}`);
    if (["succeeded", "failed", "cancelled", "timed_out"].includes(t.status)) {
      $("final").textContent = JSON.stringify(t, null, 1);
      await renderSwitch();
      return;
    }
  }
  log("ev-error", "轮询 40 秒仍未终态");
}

async function refreshTask() {
  if (!S.taskId) return;
  const r = await call($("api").value.trim(), `/v1/tasks/${S.taskId}`, { token: S.tenantKey });
  if (r.ok) $("final").textContent = JSON.stringify(r.data, null, 1);
  await renderSwitch();
}

async function renderSwitch() {
  const r = await call($("mock").value.trim(), "/__mock/state");
  if (!r.ok || !r.data || !r.data.state) return;
  const st = r.data.state, ct = r.data.counters;
  show("o-scenario",
    `scenario=${esc(st.scenario)}　strict_a4=${esc(st.strict_a4)}　vcs=${esc(st.vcs)}\n` +
    `已受理 prompt=${esc(ct.prompts)} 完成 turn=${esc(ct.turns_completed)} 中断=${esc(ct.interrupts)}`);
}

$("b-cancel").onclick = async () => {
  if (!S.taskId) return log("ev-error", "还没有任务 id。");
  const r = await call($("api").value.trim(), `/v1/tasks/${S.taskId}/cancel`, {
    method: "POST", token: S.tenantKey,
  });
  log("ev-error", `取消请求 ${r.status} → ${JSON.stringify(r.data).slice(0, 200)}`);
  await renderSwitch();
};

/* ---------- 6. 场景开关（两行按钮：场景本身在 #scenarios，A-4／vcs 开关在 #switches） ---------- */
async function onSwitch(evt) {
  const btn = evt.target.closest("button"); if (!btn) return;
  const body = {};
  if (btn.dataset.s) body.scenario = btn.dataset.s;
  if (btn.dataset.a4) body.strict_a4 = btn.dataset.a4 === "true";
  if (btn.dataset.vcs) body.vcs = btn.dataset.vcs;
  const r = await call($("mock").value.trim(), "/__mock/state", { method: "POST", body });
  if (!r.ok || !r.data || !r.data.state) {
    return show("o-scenario", `开关写入失败 ${r.status}：${esc(JSON.stringify(r.data))}`);
  }
  await renderSwitch();
}
$("scenarios").addEventListener("click", onSwitch);
$("switches").addEventListener("click", onSwitch);

/* ---------- 调用序列 ---------- */
$("b-reqs").onclick = async () => {
  const r = await call($("mock").value.trim(), "/__mock/requests?limit=40");
  if (!r.ok) return show("reqs", `读取失败 ${r.status}`);
  $("req-meta").textContent = `共记账 ${r.data.requests.length} 条（最新在上）`;
  const rows = r.data.requests.map((x) =>
    `<tr><td>${esc(new Date(x.ts * 1000).toLocaleTimeString("zh-CN", { hour12: false }))}</td>` +
    `<td>${esc(x.method)}</td><td>${esc(x.path.replace(/^\/api\/session\/[a-z0-9_]+/, "/api/session/{id}"))}</td>` +
    `<td>${esc(x.status)}</td><td>${esc(x.detail || "")}</td></tr>`).join("");
  show("reqs", `<table><thead><tr><th>时间</th><th>方法</th><th>路径</th><th>码</th><th>记账</th></tr></thead><tbody>${rows}</tbody></table>`);
};
$("b-clear").onclick = async () => { await call($("mock").value.trim(), "/__mock/state", { method: "DELETE" }); $("b-reqs").onclick(); };

/* ---------- A-4 对照 ---------- */
async function sha(prefix, text) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return prefix + [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 32);
}

$("b-diff").onclick = async () => {
  const pw = $("opw").value.trim();
  if (!pw || !S.tenantId || !S.agentId || !S.taskId) {
    return show("diffbox", "需要：OpenCode 口令、租户 id、Agent id、task id（即先跑完 1→5）。");
  }
  const sid = await sha("ses_", `${S.tenantId}\0${S.agentId}\0default`);
  const auth = ocBasic(pw);
  const msgs = await call($("mock").value.trim(), `/api/session/${sid}/message`, auth);
  if (!msgs.ok) return show("diffbox", `读取消息失败 ${msgs.status}`);
  const list = Array.isArray(msgs.data) ? msgs.data : [];
  const userId = (list.find((m) => m.info.role === "user") || {}).info?.id;
  const asstId = (list.find((m) => m.info.role === "assistant") || {}).info?.id;
  const bare = await call($("mock").value.trim(), `/session/${sid}/diff`, auth);
  const byUser = userId ? await call($("mock").value.trim(), `/session/${sid}/diff?messageID=${userId}`, auth) : null;
  const byAsst = asstId ? await call($("mock").value.trim(), `/session/${sid}/diff?messageID=${asstId}`, auth) : null;
  const cell = (r) => {
    if (!r) return "—";
    const n = Array.isArray(r.data) ? r.data.length : 0;
    return `<span class="pill ${n ? "p-ok" : "p-bad"}">${n} 项</span> ${esc(JSON.stringify(r.data).slice(0, 90))}`;
  };
  show("diffbox",
    `<table><tbody>` +
    `<tr><td>Hermes 现在的取法（app/opencode.py:357 不带参数）</td><td>${cell(bare)}</td></tr>` +
    `<tr><td>带用户消息 id（正确取法）</td><td>${cell(byUser)}</td></tr>` +
    `<tr><td>带助手消息 id（同样取不到）</td><td>${cell(byAsst)}</td></tr>` +
    `</tbody></table><div class="hint">会话 id 由本页用 SHA-256 复算：${esc(sid)}；用户消息 id ${esc(userId ?? "-")}。` +
    `与阶段 A 在真实 OpenCode 1.19.6 上的读数形状一致。</div>`);
};

renderSwitch();
