/* Hermes 阶段B 进展看板 —— 只读快照 + 本机批注
   状态一律沿用 snapshot.js 里的文档原词，本文件不推断、不改写、不合并冲突读数。 */
(function () {
  "use strict";

  var S = window.HERMES_SNAPSHOT;
  if (!S) {
    document.getElementById("list").textContent = "快照缺失：先运行 tools/extract_docs.py 生成 data/snapshot.js。";
    return;
  }

  var NOTE_KEY = "hermes-progress.notes.v1";
  var BUCKET_ORDER = [
    "句首「已」", "句首「未」", "句首「待」", "句首「部分」", "句首「不」", "句首「无」",
    "句首「现」", "句首「同上」", "词表 PASS", "词表 FAIL", "词表 BLOCKED", "词表 PENDING",
    "词表 DONE", "词表 NOT EXECUTED", "词表 收敛", "词表 暂缓", "词表 冻结", "词表 成立",
    "原句其他（看原文）", "未标注"
  ];
  var OPEN_BUCKETS = [
    "句首「未」", "句首「待」", "句首「部分」", "句首「不」", "词表 FAIL",
    "词表 BLOCKED", "词表 PENDING", "词表 NOT EXECUTED"
  ];
  var DONE_BUCKETS = ["句首「已」", "词表 PASS", "词表 DONE", "词表 收敛", "词表 成立", "词表 冻结"];

  var fileLabel = {};
  S.sources.forEach(function (d) { fileLabel[d.key] = d.label; });

  var notes = loadNotes();
  var state = {
    q: "", files: {}, cats: {}, buckets: {}, owner: {}, layers: {}, times: {},
    open: false, noted: false, sort: "source", view: "rows"
  };

  function loadNotes() {
    try { return JSON.parse(localStorage.getItem(NOTE_KEY) || "{}") || {}; }
    catch (e) { return {}; }
  }
  function saveNotes() {
    try { localStorage.setItem(NOTE_KEY, JSON.stringify(notes)); return true; }
    catch (e) { return false; }
  }

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = String(text);
    return n;
  }

  /* ---------- 出处栏 ---------- */
  (function provenance() {
    var box = document.getElementById("provenance");
    S.sources.forEach(function (d) {
      var row = el("div");
      row.appendChild(el("dt", null, d.path));
      row.appendChild(el("dd", null, d.line_count + " 行 · " + d.bytes + " B · sha256:" + d.sha16));
      box.appendChild(row);
    });
    [["生成时刻", S.generatedAt], ["条目数", S.items.length + " 条"]].forEach(function (p) {
      var row = el("div");
      row.appendChild(el("dt", null, p[0]));
      row.appendChild(el("dd", null, p[1]));
      box.appendChild(row);
    });
  })();

  /* ---------- 计数卡：谓词 + 总量 ---------- */
  function dayOf(item) {
    var m = (item.docTime || "").match(/(?:2026-)?(\d{2}-\d{2})/);
    return m ? m[1] : null;
  }
  function isOpen(item) { return OPEN_BUCKETS.indexOf(item.bucket) >= 0; }
  function isDone(item) { return DONE_BUCKETS.indexOf(item.bucket) >= 0; }

  function renderStats() {
    var total = S.items.length;
    var t = { done: 0, open: 0, owner: 0, null_: 0, defect: 0, noted: 0 };
    S.items.forEach(function (it) {
      if (isDone(it)) t.done++;
      else if (isOpen(it)) t.open++;
      else if (it.bucket === "未标注") t.null_++;
      if (it.ownerGate) t.owner++;
      if (it.category === "缺陷") t.defect++;
    });
    t.noted = Object.keys(notes).filter(function (k) { return notes[k] && notes[k].text; }).length;

    var cards = [
      { n: total, pred: "抽取条目总数", of: "两份文档全部入册行", tone: "" },
      { n: t.done, pred: "状态句首为「已／PASS／收敛」", of: "／ 全部条目 " + total, tone: "ok" },
      { n: t.open, pred: "状态句首为「未／待／部分／FAIL／BLOCKED」", of: "／ 全部条目 " + total, tone: "bad" },
      { n: t.null_, pred: "文档未标注状态", of: "／ 全部条目 " + total, tone: "" },
      { n: t.owner, pred: "卡在业主（文档内命中业主字样）", of: "／ 全部条目 " + total, tone: "warn" },
      { n: t.defect, pred: "缺陷条目 N-x", of: "／ 全部条目 " + total, tone: "" },
      { n: t.noted, pred: "已写本机批注", of: "／ 仅存本机浏览器", tone: "" }
    ];
    var strip = document.getElementById("statstrip");
    strip.textContent = "";
    cards.forEach(function (c) {
      var box = el("div", "stat");
      if (c.tone) box.setAttribute("data-tone", c.tone);
      box.appendChild(el("div", "stat-n", c.n));
      box.appendChild(el("div", "stat-pred", c.pred));
      box.appendChild(el("div", "stat-of", c.of));
      strip.appendChild(box);
    });
  }

  /* ---------- 筛选面 ---------- */
  function facet(map, pick) {
    var counts = {};
    S.items.forEach(function (it) {
      var keys = pick(it);
      if (!keys || !keys.length) keys = ["（无）"];
      keys.forEach(function (k) { counts[k] = (counts[k] || 0) + 1; });
    });
    return Object.keys(counts).map(function (k) { return { k: k, n: counts[k] }; })
      .sort(function (a, b) { return map ? map.indexOf(a.k) - map.indexOf(b.k) || b.n - a.n : b.n - a.n || (a.k < b.k ? -1 : 1); });
  }

  function chipGroup(hostId, list, store, label) {
    var host = document.getElementById(hostId);
    list.forEach(function (f) {
      var btn = el("button", "chip");
      btn.type = "button";
      btn.setAttribute("aria-pressed", "false");
      btn.appendChild(el("span", null, f.k === "（无）" ? label + "未标注" : f.k));
      btn.appendChild(el("span", "chip-n", f.n));
      btn.addEventListener("click", function () {
        store[f.k] = !store[f.k];
        btn.setAttribute("aria-pressed", store[f.k] ? "true" : "false");
        render();
      });
      host.appendChild(btn);
    });
  }

  chipGroup("f-files", facet(null, function (it) { return [fileLabel[it.source.file]]; }), state.files, "文档");
  chipGroup("f-cats", facet(null, function (it) { return [it.category]; }), state.cats, "类别");
  chipGroup("f-buckets", facet(BUCKET_ORDER, function (it) { return [it.bucket]; }), state.buckets, "状态");
  chipGroup("f-owner", facet(["是", "否"], function (it) { return [it.ownerGate ? "是" : "否"]; }), state.owner, "卡业主");
  var layerFacet = facet(null, function (it) { return it.layers; });
  var timeFacet = facet(null, function (it) { var d = dayOf(it); return d ? [d] : []; });
  chipGroup("f-layers", layerFacet, state.layers, "层");
  chipGroup("f-times", timeFacet, state.times, "轮次");

  function nullCount(list) {
    var hit = list.filter(function (f) { return f.k === "（无）"; })[0];
    return hit ? hit.n : 0;
  }

  document.getElementById("bucket-rule").textContent =
      "归类只看状态标签句首字，映射：已／未／待／部分／不／无／现 ＋ 词表 PASS·FAIL·BLOCKED·PENDING·DONE·NOT EXECUTED·收敛·暂缓·冻结·成立；取不到即「原句其他」，无状态即「未标注」。";
  document.getElementById("open-rule").textContent =
      "「前置未收敛」＝归类落在 未／待／部分／不／FAIL／BLOCKED／PENDING／NOT EXECUTED 的条目；「原句其他」与「未标注」不计入，避免替文档下结论。";
  document.getElementById("layer-rule").textContent =
      "「层未标注 " + nullCount(layerFacet) + "」＝条目抄录的文字（表格整行、勾选行或章节标题）里没出现这些层名原词：平台层、运行时层、Hermes Provider（平台层的模型服务商管理）、OpenCode Provider（运行时层的模型接口配置）、两运行时、现役容器、配置卷。没出现只说明文档没写归属层，不代表它不属于任何一层。其余标签＝文档内命中的层名原词，同一条可命中多枚（每条最多列 6 枚），故各标签之和可大于条目总数 " + S.items.length + "。";
  document.getElementById("time-rule").textContent =
      "「轮次未标注 " + nullCount(timeFacet) + "」＝条目抄录的文字里没出现日期（形如 12-19 或 2026-12-19）。没出现只说明文档没写取证时刻，不代表这件事没被验证过。其余标签＝按标题顺序命中的第一枚日期，同一条只计一次。";

  /* ---------- 过滤 + 排序 ---------- */
  function anyTrue(o) { return Object.keys(o).some(function (k) { return o[k]; }); }

  function matches(it) {
    if (anyTrue(state.files) && !state.files[fileLabel[it.source.file]]) return false;
    if (anyTrue(state.cats) && !state.cats[it.category]) return false;
    if (anyTrue(state.buckets) && !state.buckets[it.bucket]) return false;
    if (anyTrue(state.owner) && !state.owner[it.ownerGate ? "是" : "否"]) return false;
    if (anyTrue(state.layers) && !(it.layers.length ? it.layers : ["（无）"]).some(function (l) { return state.layers[l]; })) return false;
    if (anyTrue(state.times) && !state.times[dayOf(it) || "（无）"]) return false;
    if (state.open && !isOpen(it)) return false;
    if (state.noted && !(notes[it.id] && notes[it.id].text)) return false;
    if (state.q) {
      var hay = [it.key, it.title, it.status, it.statusRaw, it.category, it.desc, it.evidence,
        it.anchor, it.tier, it.raw, it.source.section, dayOf(it)].join(" ").toLowerCase();
      if (hay.indexOf(state.q) < 0) return false;
    }
    return true;
  }

  var FILE_ORDER = {};
  S.sources.forEach(function (d, i) { FILE_ORDER[d.key] = i; });

  function sortItems(list) {
    var f = {
      source: function (a, b) {
        return (FILE_ORDER[a.source.file] - FILE_ORDER[b.source.file])
          || (a.source.line - b.source.line)
          || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
      },
      cat: function (a, b) { return a.category.localeCompare(b.category, "zh") || a.source.line - b.source.line; },
      status: function (a, b) {
        return BUCKET_ORDER.indexOf(a.bucket) - BUCKET_ORDER.indexOf(b.bucket)
          || (a.status || "").localeCompare(b.status || "", "zh");
      },
      owner: function (a, b) { return (b.ownerGate ? 1 : 0) - (a.ownerGate ? 1 : 0) || a.source.line - b.source.line; }
    }[state.sort];
    return list.slice().sort(f);
  }

  /* ---------- 列表 ---------- */
  function toneFor(it) {
    if (it.bucket === "未标注") return "var(--null)";
    if (isOpen(it)) return "var(--bad)";
    if (isDone(it)) return "var(--ok)";
    return "var(--warn)";
  }

  function row(it) {
    var b = el("button", "item");
    b.type = "button";
    b.style.setProperty("--tone", toneFor(it));
    b.appendChild(el("span", "item-key", it.key || it.category));

    var main = el("div", "item-main");
    main.appendChild(el("span", "item-title", it.title));
    var meta = el("div", "item-meta");
    meta.appendChild(el("code", null, it.source.file + ":" + it.source.line));
    meta.appendChild(el("span", null, it.category));
    if (it.tier) meta.appendChild(el("span", null, it.tier));
    if (it.deps.length) meta.appendChild(el("span", null, "前置 " + it.deps.join(" ")));
    if (notes[it.id] && notes[it.id].text) meta.appendChild(el("span", "stamp-note", "本机批注"));
    main.appendChild(meta);
    b.appendChild(main);

    var side = el("div", "item-side");
    var stamp = el("span", "stamp", it.status || "未标注");
    if (!it.status) stamp.classList.add("stamp-muted");
    side.appendChild(stamp);
    if (it.ownerGate) side.appendChild(el("span", "stamp stamp-owner", "待业主"));
    b.appendChild(side);

    b.addEventListener("click", function () { openSheet(it); });
    return b;
  }

  function render() {
    renderStats();
    var shown = sortItems(S.items.filter(matches));
    var list = document.getElementById("list");
    list.textContent = "";
    list.className = "list" + (state.view === "cards" ? " view-cards" : "");
    shown.forEach(function (it) { list.appendChild(row(it)); });
    document.getElementById("empty").hidden = shown.length > 0;
    document.getElementById("result-count").textContent =
      "显示 " + shown.length + " ／ 全部条目 " + S.items.length;
    var on = [
      anyTrue(state.files) ? "文档" + Object.keys(state.files).filter(function (k) { return state.files[k]; }).length : "",
      anyTrue(state.cats) ? "类别" + Object.keys(state.cats).filter(function (k) { return state.cats[k]; }).length : "",
      anyTrue(state.buckets) ? "状态" + Object.keys(state.buckets).filter(function (k) { return state.buckets[k]; }).length : "",
      anyTrue(state.owner) ? "卡业主" : "", anyTrue(state.layers) ? "层" : "",
      anyTrue(state.times) ? "轮次" : "", state.open ? "前置未收敛" : "",
      state.noted ? "有批注" : "", state.q ? "关键词" : ""
    ].filter(Boolean);
    document.getElementById("rail-foot").textContent = on.length
      ? "生效条件：" + on.join(" ／ ") + "。清空后即回到文档原序。"
      : "未加筛选，按出处文档行序显示全部条目。";
  }

  /* ---------- 详情 ---------- */
  var lastFocus = null;

  function field(dl, dt, val, quote) {
    if (val == null || val === "") return;
    dl.appendChild(el("dt", null, dt));
    var dd = el("dd", quote ? "quote" : null, val);
    dl.appendChild(dd);
  }

  function openSheet(it) {
    lastFocus = document.activeElement;
    var body = document.getElementById("sheet-body");
    body.textContent = "";
    document.getElementById("sheet-title").textContent = (it.key ? it.key + " · " : "") + it.title;

    var dl = el("dl");
    field(dl, "状态标签（文档原词）", it.status || "文档未标注");
    field(dl, "状态原句", it.statusRaw);
    field(dl, "状态归类", it.bucket);
    field(dl, "取法", it.statusFrom);
    field(dl, "汇报档／五分档", it.tier);
    field(dl, "出处", fileLabel[it.source.file] + " · " + it.source.file + ":" + it.source.line
      + (it.source.table ? "（表起 L" + it.source.table + " · 第 " + it.source.row + " 行）" : "（非表格行，按标题／正文定位）"));
    field(dl, "章节链", it.source.section);
    field(dl, "文档内标注的时间", it.docTime);
    field(dl, "条目类别", it.category);
    field(dl, "说明", it.desc);
    field(dl, "前置编号", it.deps.join("、"));
    field(dl, "文档内命中的层", it.layers.join("、"));
    field(dl, "锚点／落点", it.anchor);
    field(dl, "证据列", it.evidence);
    field(dl, "原行（截断 700 字）", it.raw, true);
    body.appendChild(dl);

    var noteLabel = el("label", "field-label", "本机批注（不写回文档、不上传）");
    noteLabel.htmlFor = "note-box";
    var wrap = el("div");
    wrap.appendChild(noteLabel);
    var ta = document.createElement("textarea");
    ta.id = "note-box";
    ta.placeholder = "只给自己看的批注。保存在本机浏览器 localStorage，换设备／清缓存即失。";
    ta.value = (notes[it.id] && notes[it.id].text) || "";
    wrap.appendChild(ta);

    var acts = el("div", "sheet-actions");
    var flag = el("span", "note-flag", (notes[it.id] && notes[it.id].text)
      ? "已存 · " + notes[it.id].savedAt : "尚无批注");
    var save = el("button", "btn", "保存批注");
    save.type = "button";
    save.addEventListener("click", function () {
      var txt = ta.value.trim();
      if (txt) notes[it.id] = { text: txt, savedAt: new Date().toLocaleString("zh-CN", { hour12: false }) };
      else delete notes[it.id];
      var ok = saveNotes();
      flag.textContent = ok ? (txt ? "已存本机 · " + notes[it.id].savedAt : "已清空")
        : "本机存储不可用，批注未保存";
      render();
    });
    var clr = el("button", "btn btn-ghost", "清除");
    clr.type = "button";
    clr.style.width = "auto";
    clr.addEventListener("click", function () {
      ta.value = "";
      delete notes[it.id];
      saveNotes();
      flag.textContent = "已清空";
      render();
    });
    acts.appendChild(save);
    acts.appendChild(clr);
    acts.appendChild(flag);
    wrap.appendChild(acts);
    body.appendChild(wrap);

    document.getElementById("sheet").hidden = false;
    document.getElementById("scrim").hidden = false;
    ta.focus();
  }

  function closeSheet() {
    document.getElementById("sheet").hidden = true;
    document.getElementById("scrim").hidden = true;
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }
  document.getElementById("sheet-close").addEventListener("click", closeSheet);
  document.getElementById("scrim").addEventListener("click", closeSheet);
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && !document.getElementById("sheet").hidden) closeSheet();
  });

  /* ---------- 控件接线 ---------- */
  document.getElementById("q").addEventListener("input", function (e) {
    state.q = e.target.value.trim().toLowerCase();
    render();
  });
  document.getElementById("sort").addEventListener("change", function (e) {
    state.sort = e.target.value; render();
  });
  document.getElementById("view").addEventListener("change", function (e) {
    state.view = e.target.value; render();
  });
  document.getElementById("f-open").addEventListener("change", function (e) {
    state.open = e.target.checked; render();
  });
  document.getElementById("f-noted").addEventListener("change", function (e) {
    state.noted = e.target.checked; render();
  });
  document.getElementById("reset").addEventListener("click", function () {
    state.q = ""; state.open = false; state.noted = false;
    // 就地删键：chipGroup 闭包持有这些对象，整体换掉会让重置后的 chip 写进废弃对象、筛选失效
    ["files", "cats", "buckets", "owner", "layers", "times"].forEach(function (k) {
      Object.keys(state[k]).forEach(function (sel) { delete state[k][sel]; });
    });
    document.getElementById("q").value = "";
    document.getElementById("f-open").checked = false;
    document.getElementById("f-noted").checked = false;
    document.querySelectorAll(".chip").forEach(function (c) { c.setAttribute("aria-pressed", "false"); });
    render();
  });

  /* ---------- 口径说明 ---------- */
  (function rules() {
    var host = document.getElementById("rules-note");
    host.appendChild(el("p", null, S.note));
    var inc = el("table");
    var ihead = el("thead");
    var ihr = el("tr");
    ["出处文档", "表起始行", "行数", "条目类别"].forEach(function (h) { ihr.appendChild(el("th", null, h)); });
    ihead.appendChild(ihr);
    inc.appendChild(ihead);
    var tb = el("tbody");
    S.rules.included.forEach(function (r) {
      var tr = el("tr");
      [fileLabel[r.file] + "（" + r.file + "）", "L" + r.table, r.rows, r.category]
        .forEach(function (c) { tr.appendChild(el("td", null, c)); });
      tb.appendChild(tr);
    });
    inc.appendChild(tb);
    host.appendChild(inc);

    host.appendChild(el("p", null, "未纳入的表共 " + S.rules.excluded.length
      + " 张。它们仍是文档的一部分，只是行不是独立条目，看板不把它们当条目计数。"));
    var exc = el("table");
    var ehr = el("tr");
    ["出处文档", "表起始行", "行数", "表头", "未纳入原因"].forEach(function (h) { ehr.appendChild(el("th", null, h)); });
    exc.appendChild(el("thead")).appendChild(ehr);
    var etb = el("tbody");
    S.rules.excluded.forEach(function (r) {
      var tr = el("tr");
      [r.file, "L" + r.line, r.rows, r.header, r.why].forEach(function (c) { tr.appendChild(el("td", null, c)); });
      etb.appendChild(tr);
    });
    exc.appendChild(etb);
    host.appendChild(exc);

    var ol = el("ol");
    S.rules.notes.forEach(function (n) { ol.appendChild(el("li", null, n)); });
    host.appendChild(el("p", null, "抽取判据："));
    host.appendChild(ol);
    host.appendChild(el("p", null, "状态词表（仅用于无状态列的表做行内命中）：" + S.rules.statusVocab.join("、")));
    host.appendChild(el("p", null, "批注只存本机浏览器，未接任何服务端；本站本轮未发布公网。"));
    host.appendChild(el("p", null, "筛选状态对象生命周期约束：清空筛选必须原地清理已有状态对象，"
      + "不得整体替换对象引用。所有依赖该对象的事件闭包必须保持有效。"
      + "回归检查必须包含「清空全部筛选→重新点击原 chip→结果正确」这一序列。"));
    host.appendChild(el("p", null, "本约束的来源读数：2026-12-19 实测到违反该约束的缺陷——点「清空全部筛选」后"
      + "六组筛选按钮全部失效、条目数停在 170；修复＝清空改为就地删键；重跑 42 项功能回归通过，"
      + "其中含上面那句要求的序列。证据见本机归档 funccheck-20261219.json 与 funccheck-20261219-footer.json，"
      + "原始失败记录未覆盖。"));
  })();

  render();
})();
