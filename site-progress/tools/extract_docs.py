#!/usr/bin/env python3
"""从阶段B方案件与台账逐行抽取带状态语义的条目，生成看板快照 data/snapshot.js。"""
import hashlib
import json
import os
import re
import time

REPO = "/home/extra/hermes_agent_platform"
SRC = {
    "plan": REPO + "/docs/phase-b-plan.md",
    "ledger": REPO + "/docs/opencode-integration-checklist.md",
}
OUT = REPO + "/site-progress/data/snapshot.js"
SEP = re.compile(r"^\s*\|?[\s:|-]{3,}\|?\s*$")
HEAD = re.compile(r"^(#{1,6})\s+(.*)$")
BOX = re.compile(r"^\s*- \[([ xX])\]\s+(.*)$")
DOCTIME = re.compile(r"2026-12-\d{2}|\b12-\d{2}\b|\b\d{2}:\d[0-9x]\B|\b\d{2}:5x")

STATUS_TOKENS = [
    "已实现（工作树）", "部分实现", "未实现", "已落地", "已完成", "未完成",
    "已裁已落地", "已裁暂缓", "已裁", "已收敛", "收敛", "暂缓", "待重议", "冻结",
    "未执行", "已执行", "未验证", "未修", "已修", "待点名", "待业主", "PENDING", "NOT EXECUTED",
    "BLOCKED", "PASS", "FAIL", "DONE", "待办", "未落地", "未开始", "部分完成", "已首跑",
]
STATUS_RE = re.compile("|".join(re.escape(t) for t in STATUS_TOKENS))
OWNER_RE = re.compile(r"业主点名|待业主|由业主|业主提供|业主裁|业主本人|待业主裁")
LAYER_RE = re.compile(r"平台层|运行时层|Hermes Provider|OpenCode Provider|两运行时|现役容器|配置卷")
ID_RE = re.compile(r"\b(?:B-\d\d(?:-[a-z])?|C-\d|N-\d|A-\d|P\d)\b")


def load(key):
    path = SRC[key]
    raw = open(path, encoding="utf-8").read()
    return {
        "key": key,
        "label": "阶段B 方案件" if key == "plan" else "未完成需求清单（台账）",
        "path": path.replace(REPO + "/", ""),
        "lines": raw.splitlines(),
        "line_count": raw.count("\n") + (0 if raw.endswith("\n") else 1),
        "bytes": len(raw.encode("utf-8")),
        "sha16": hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16],
        "mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(path))),
    }


def chain_of(lines, idx):
    stack = []
    for i in range(idx):
        m = HEAD.match(lines[i])
        if m:
            stack = stack[: len(m.group(1)) - 1] + [m.group(2).strip()]
    return stack


def doc_time(chain, header_line):
    hits = DOCTIME.findall(" ".join(chain) + " " + header_line)
    if not hits:
        return None
    date = next((h for h in hits if re.match(r"(2026-)?12-\d{2}$", h)), None)
    clock = next((h for h in hits if ":" in h), None)
    if date and not date.startswith("2026"):
        date = "2026-" + date
    return " ".join(x for x in (date, clock) if x) or None


def clean(s):
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"`([^`]*)`", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


PREFIX_BUCKETS = [
    ("已", "句首「已」"), ("未", "句首「未」"), ("待", "句首「待」"), ("现", "句首「现」"),
    ("部分", "句首「部分」"), ("不", "句首「不」"), ("无", "句首「无」"), ("同上", "句首「同上」"),
    ("PASS", "词表 PASS"), ("FAIL", "词表 FAIL"), ("BLOCKED", "词表 BLOCKED"),
    ("PENDING", "词表 PENDING"), ("DONE", "词表 DONE"), ("NOT EXECUTED", "词表 NOT EXECUTED"),
    ("收敛", "词表 收敛"), ("暂缓", "词表 暂缓"), ("冻结", "词表 冻结"), ("成立", "词表 成立"),
]


def bucket(head):
    for pre, name in PREFIX_BUCKETS:
        if head.startswith(pre):
            return name
    return "原句其他（看原文）"


def status_from(cells, status_col=None):
    if status_col is not None and status_col < len(cells) and clean(cells[status_col]):
        raw = clean(cells[status_col])
        head = re.split(r"[。；;：,，]", raw)[0][:26]
        return head, raw, bucket(head), "取状态列第 %d 格首句；句中出现 PASS／FAIL 不参与归类" % (status_col + 1)
    for n, c in enumerate(cells):
        if n == 0:
            continue
        m = STATUS_RE.search(c)
        if m:
            return m.group(0), clean(c), bucket(m.group(0)), "第 %d 格内嵌标记「%s」" % (n + 1, m.group(0))
    # 文档也把状态词写在编号格里（如「B-02-a（已完成：…）」），故第 1 格作最后兜底，仅在其余格无标记时取。
    m = STATUS_RE.search(cells[0]) if cells else None
    if m:
        return m.group(0), clean(cells[0]), bucket(m.group(0)), "第 1 格（编号格）内嵌标记「%s」" % m.group(0)
    return None, None, "未标注", "该表无状态列且行内无词表标记，按「文档未标注」处理"


def iter_tables(lines):
    i, n = 0, len(lines)
    while i < n:
        if lines[i].lstrip().startswith("|") and i + 1 < n and SEP.match(lines[i + 1]):
            hdr = [c.strip() for c in lines[i].strip().strip("|").split("|")]
            rows, j = [], i + 2
            while j < n and lines[j].lstrip().startswith("|"):
                rows.append([c.strip() for c in lines[j].strip().strip("|").split("|")])
                j += 1
            yield i + 1, hdr, rows
            i = j
        else:
            i += 1


def col_of(hdr, *keys):
    for k in keys:
        for i, h in enumerate(hdr):
            if k in h:
                return i
    return None


RULES = {
    # Anchored by heading text plus a header-cell token, not by absolute line numbers: the two
    # source docs are appended to constantly, so a line anchor silently drops whole categories
    # the moment somebody above it grows (observed 12-19 05:2x: 6 of 13 plan categories vanished).
    "plan": [
        ("正式决策", "编号 | 决策", "业主裁定", dict(title=1, status=2)),
        ("需求清单", "需求项", "阶段B需求", dict(title=1, status=5, deps=(3, 4), desc=2)),
        ("现状列实测更正", "原表所写", "实测更正", dict(title=0, status=2, evidence=3)),
        ("现状列实测更正", "现况实测", "现况读数", dict(title=0, status=None, evidence=2)),
        ("任务拆分与依赖映射", "子任务", "实施子任务", dict(title=0, status=None, deps=(5,), desc=1, anchor=2)),
        ("平台层通用多供应商架构", "落点（文件:行", "平台层五层", dict(title=0, status=3, desc=1, evidence=2)),
        ("平台层通用多供应商架构", "业主七项平台能力", "七项能力映射", dict(title=0, status=3, deps=(1,), desc=2)),
        ("待业主提供的物料", "卡住的需求", "待业主物料", dict(title=0, status=None, deps=(2,), desc=1)),
        ("实施顺序", "出口判据", "实施顺序", dict(title=1, status=None, deps=(2,), evidence=3)),
        ("待裁与未核实", "项 | 状态 | 依据", "待裁与未核实", dict(title=0, status=1, evidence=2)),
        ("后续汇报的三档口径", "判定证据", "汇报档三档", dict(title=1, status=None, evidence=3)),
        ("本轮状态五分", "业主判定的状态", "状态五分", dict(title=0, status=1, evidence=2)),
    ],
    "ledger": [
        ("阶段 A 逐项实测", "实测读数", "阶段A逐项实测", dict(title=0, status=3, desc=1, evidence=2)),
        ("Provider", "业主验收条", "业主验收条", dict(title=0, status=1, evidence=2)),
        ("通用多供应商架构", "与目标的差距", "架构层差距", dict(title=0, status=1, desc=2, evidence=3)),
        ("C-1～C-8", "项 | 裁定", "C项裁定", dict(title=0, status=4, desc=1, evidence=2, anchor=3)),
        ("C-1～C-8", "档 | 业主口径", "状态五分（另侧）", dict(title=0, status=1, evidence=2)),
    ],
}
EXCLUDED_REASON = "取证／读数／哈希类证据表，行不是独立条目，仅作为对应条目的证据出处"


def build():
    docs = {k: load(k) for k in SRC}
    items, consumed, excluded, matched = [], {}, [], []

    for key, d in docs.items():
        lines = d["lines"]
        for start, hdr, rows in iter_tables(lines):
            chain = chain_of(lines, start - 1)
            section = " › ".join(chain[-2:]) if chain else ""
            head_text = " › ".join(chain)
            header_text = " | ".join(hdr)
            hit = next((r for r in RULES[key] if r[0] in head_text and r[1] in header_text), None)
            if not hit:
                excluded.append({"file": key, "line": start, "header": " / ".join(hdr),
                                 "rows": len(rows), "why": EXCLUDED_REASON})
                continue
            _, _, cat, spec = hit
            sc = col_of(hdr, "状态", "结论", "判定") if spec.get("status") is None else spec.get("status")
            tc = col_of(hdr, "档") if cat in ("汇报档三档", "状态五分", "状态五分（另侧）") else None
            for rn, row in enumerate(rows):
                ti = spec.get("title", 0)
                if ti >= len(row) or not clean(row[ti]):
                    continue
                title = clean(row[ti])
                if len(title) > 120:
                    title = title[:120] + "…"
                cid = "%s:%d:%d" % (key, start, rn + 1)
                st_col = spec.get("status") if spec.get("status") is not None else sc
                st, st_raw, st_cls, st_from = status_from(row, st_col)
                deps = []
                for dc in spec.get("deps", ()):
                    if dc < len(row):
                        deps += [x for x in ID_RE.findall(row[dc]) if x not in deps]
                anchor = clean(row[spec["anchor"]]) if spec.get("anchor") is not None and spec["anchor"] < len(row) else None
                blob = " ".join(row)
                ident = ID_RE.search(
                    (row[0] if row else "") + " " + (row[ti] if ti < len(row) else ""))
                items.append({
                    "id": cid,
                    "key": ident.group(0) if ident else None,
                    "title": title,
                    "category": cat,
                    "status": st or None,
                    "statusRaw": st_raw,
                    "bucket": st_cls,
                    "statusFrom": st_from,
                    "source": {"file": key, "line": start + rn + 1, "table": start,
                               "row": rn + 1, "section": section},
                    "docTime": doc_time(chain, hdr and " / ".join(hdr) or ""),
                    "raw": " | ".join(clean(c) for c in row if c)[:700],
                    "deps": deps,
                    "ownerGate": bool(OWNER_RE.search(blob)) or cat == "待业主物料",
                    "layers": sorted(set(LAYER_RE.findall(blob)))[:6],
                    "desc": clean(row[spec["desc"]])[:300] if spec.get("desc") is not None and spec["desc"] < len(row) else None,
                    "evidence": clean(row[spec["evidence"]])[:500] if spec.get("evidence") is not None and spec["evidence"] < len(row) else None,
                    "anchor": anchor[:200] if anchor else None,
                    "tier": clean(row[tc])[:40] if tc is not None and tc < len(row) else None,
                })
            consumed[start] = len(rows)
            matched.append({"file": key, "table": start, "rows": len(rows), "category": cat})

    for key, d in docs.items():
        lines = d["lines"]
        group = None
        for i, ln in enumerate(lines):
            m = HEAD.match(ln)
            if m and len(m.group(1)) <= 3:
                group = None
            b = BOX.match(ln)
            if not b:
                continue
            ch = chain_of(lines, i)
            if not group:
                group = ch[1] if len(ch) > 1 else ch[0]
            sub = ch[2] if len(ch) > 2 else None
            txt = clean(b.group(2))
            items.append({
                "id": "%s:box:%d" % (key, i + 1),
                "key": None,
                "title": txt[:120] + ("…" if len(txt) > 120 else ""),
                "category": "清单勾选",
                "status": "已完成" if b.group(1) != " " else "未完成",
                "statusRaw": None,
                "bucket": "句首「已」" if b.group(1) != " " else "句首「未」",
                "statusFrom": "勾选框原生状态 `- [%s]`" % b.group(1),
                "source": {"file": key, "line": i + 1, "table": None, "row": None,
                           "section": " › ".join(ch[-2:])},
                "docTime": None,
                "raw": ln.strip()[:700],
                "deps": [],
                "ownerGate": bool(OWNER_RE.search(txt)),
                "layers": sorted(set(LAYER_RE.findall(txt)))[:6],
                "desc": sub,
                "evidence": None,
                "anchor": None,
                "group": group,
                "sub": sub,
                "tier": None,
            })

    lines = docs["ledger"]["lines"]
    head_hits = {}
    for i, ln in enumerate(lines):
        m = HEAD.match(ln)
        if not m or len(m.group(1)) > 4:
            continue
        text = m.group(2).strip()
        for nid in dict.fromkeys(re.findall(r"N-\d", text)):
            direct = bool(re.match(r"^[\d.]+\s+%s\s" % nid, text))
            cur = head_hits.setdefault(nid, [])
            if not any(h[0] == i + 1 for h in cur):
                cur.append((i + 1, text, direct))
    for nid in sorted(set(re.findall(r"N-\d", "\n".join(lines)))):
        hits = head_hits.get(nid) or []
        if hits:
            direct = [h for h in hits if h[2]]
            line, h = (direct or hits)[0][:2]
            src_note = "章节标题（另有 %d 处提及：%s）" % (
                len(hits) - 1, ", ".join(str(x[0]) for x in hits[1:8])) if len(hits) > 1 else "章节标题"
        else:
            line = next((i + 1 for i, ln in enumerate(lines) if nid in ln), None)
            h = clean(lines[line - 1])[:120] if line else nid
            src_note = "台账内无同名章节标题，仅正文提及（未标状态）"
        m = STATUS_RE.search(h)
        hit_line = None
        if not m and line:
            for j in range(line, min(line + 40, len(lines))):
                if HEAD.match(lines[j]) and j > line:
                    break
                m = STATUS_RE.search(lines[j])
                if m:
                    hit_line = j + 1
                    break
        if m and not hit_line and not hits:
            src_note = src_note.replace("（未标状态）", "（状态取该行）")
        if hit_line:
            src_note = src_note.replace("（未标状态）", "（状态取正文第 %d 行）" % hit_line)
        src_from = ("%s内嵌标记「%s」" % ("章节标题" if hits else "正文首次提及行", m.group(0))
                    if m and not hit_line else (
            "本节正文第 %d 行命中「%s」" % (hit_line, m.group(0)) if m and hit_line else src_note))
        items.append({
            "id": "ledger:defect:%s" % nid, "key": nid,
            "title": clean(h)[:120], "category": "缺陷",
            "status": m.group(0) if m else None,
            "statusRaw": clean(h) if m else None,
            "bucket": bucket(m.group(0)) if m else "未标注",
            "statusFrom": src_from,
            "source": {"file": "ledger", "line": line, "table": None, "row": None,
                       "section": src_note},
            "docTime": doc_time([h], ""), "raw": clean(h)[:700],
            "deps": [], "ownerGate": bool(OWNER_RE.search(h)),
            "layers": sorted(set(LAYER_RE.findall(h)))[:6],
            "desc": "缺陷编号 %s；出处口径＝%s" % (nid, src_note),
            "evidence": None, "anchor": None, "tier": None,
        })

    tiers = {}
    for it in items:
        if it["category"] in ("汇报档三档", "状态五分", "状态五分（另侧）"):
            tiers.setdefault(it["category"], []).append((it["title"], (it["evidence"] or "") + (it["status"] or "")))
    for it in items:
        if it["category"] in ("汇报档三档", "状态五分", "状态五分（另侧）"):
            it["tier"] = None
    for it in items:
        if it["tier"] or it["key"] is None:
            continue
        for cat, rows in tiers.items():
            for name, blob in rows:
                if it["key"] in blob:
                    it["tier"] = "%s：%s" % (cat, name)
                    break
            if it["tier"]:
                break

    return docs, items, consumed, excluded, matched


def main():
    docs, items, consumed, excluded, matched = build()
    counts = {}
    for it in items:
        counts[it["category"]] = counts.get(it["category"], 0) + 1
    snap = {
        "generatedAt": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
        "note": "本快照由 tools/extract_docs.py 从两份 markdown 逐行抽取生成；状态值一律取文档原词，"
                "抽取不到状态的条目为「文档未标注」，看板不推断、不改写、不合并冲突读数。",
        "sources": [
            {k: v for k, v in d.items() if k != "lines"} for d in docs.values()
        ],
        "rules": {
            "included": matched,
            "excluded": excluded,
            "statusVocab": STATUS_TOKENS,
            "notes": [
                "有「状态／结论／判定」列的表按该列取状态；无状态列的表按行内嵌标记命中（先第 2 格起、再兜底第 1 格编号），命中不到即留空。",
                "§11 版本记录整表不入条目：它是文档自身的变更日志，不是项目事项。",
                "汇报档／五分档标签只在文档某档成员格里点名到该条目编号时才挂，未点名留空。",
                "冲突读数（如「仍有 8 红」与「95 过／0 红」）各自成条并列显示，不择一。",
                "有状态列的表：标签＝该列首句截断（≤26 字），句子中段出现的 PASS／FAIL 不参与归类，避免把"
                "「不能标记测试 PASS」读成 PASS；无状态列的表：先取第 2 格起的行内词表标记，取不到再兜底取第 1 格（编号格）；"
                "两处都取不到＝未标注。",
                "筛选用的「状态归类」只看标签句首字（已／未／待／部分／不／成立…），归类映射在本看板图例内公开。",
            ],
        },
        "counts": counts,
        "items": items,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    body = "// 生成件，请勿手改；重跑 tools/extract_docs.py 覆盖\nwindow.HERMES_SNAPSHOT = " + \
        json.dumps(snap, ensure_ascii=False, indent=1) + ";\n"
    open(OUT, "w", encoding="utf-8").write(body)
    print("items=%d cats=%d excluded_tables=%d out=%dKB"
          % (len(items), len(counts), len(excluded), len(body.encode("utf-8")) // 1024))
    print(json.dumps(counts, ensure_ascii=False))


if __name__ == "__main__":
    main()
