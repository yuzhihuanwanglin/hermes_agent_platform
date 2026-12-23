#!/usr/bin/env bash
# 无浏览器的一键端到端探针：把逐环节读数写进 demo/logs/<时间戳>/，供复核。
set -euo pipefail
cd "$(dirname "$0")"

ENV_FILE=".env.demo"
[[ -f "$ENV_FILE" ]] || { echo "先跑 bash up.sh" >&2; exit 1; }
API="http://127.0.0.1$(grep -m1 '^DEMO_API_PORT=' "$ENV_FILE" | cut -d= -f2 | sed 's/^/:/')"
MOCK="http://127.0.0.1$(grep -m1 '^DEMO_MOCK_PORT=' "$ENV_FILE" | cut -d= -f2 | sed 's/^/:/')"
ADMIN="$(grep -m1 '^ADMIN_API_KEY=' "$ENV_FILE" | cut -d= -f2-)"
OPW="$(grep -m1 '^OPENCODE_PASSWORD=' "$ENV_FILE" | cut -d= -f2-)"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="logs/$STAMP"
mkdir -p "$OUT"

json() { python3 -c "
import json,sys
node=json.load(sys.stdin)
for step in sys.argv[1].split('.'):
    node = node[int(step)] if isinstance(node, list) else node[step]
print(node if not isinstance(node,(dict,list)) else json.dumps(node,ensure_ascii=False))
" "$1"; }

echo "== 1 后端与运行时 =="
curl -fsS "$API/health" -o "$OUT/health.json"; echo "  /health -> $(cat "$OUT/health.json")"
curl -fsS -u "opencode:$OPW" "$MOCK/api/session?limit=1" -o "$OUT/mock-health.json"
echo "  mock 健康(Basic Auth) -> $(head -c 80 "$OUT/mock-health.json")"

echo "== 2 建租户 =="
# TenantCreate 要求调用方自带 api_key（>=16 字），服务端只存哈希、明文回显这一次
TEN_KEY="tk_probe_${STAMP}_$(head -c 12 /dev/urandom | base64 | tr -d '/+=')"
curl -fsS -X POST "$API/v1/admin/tenants" -H "Authorization: Bearer $ADMIN" -H 'Content-Type: application/json' \
  -d '{"name":"probe-'"$STAMP"'","api_key":"'"$TEN_KEY"'","concurrency_limit":2}' -o "$OUT/tenant.json"
TENANT="$(json "id" < "$OUT/tenant.json")"; KEY="$(json "api_key" < "$OUT/tenant.json")"
echo "  tenant=$TENANT api_key=<已写入 $OUT/tenant.json>"

echo "== 3 建 Agent =="
curl -fsS -X POST "$API/v1/agents" -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"name":"probe-agent","model":"gpt-4.1","memory_mode":"none","tools":[]}' -o "$OUT/agent.json"
AGENT="$(json "id" < "$OUT/agent.json")"
echo "  agent=$AGENT"

echo "== 4 绑定 OpenCode 运行时 =="
OURL="http://opencode-mock:4096"
# 一个 OpenCode 地址只允许绑一个 Agent（agents.opencode_base_url 唯一索引），
# 先解绑上一轮探针留下的 Agent，保证本脚本可重复跑。
curl -fsS "$API/v1/admin/agents" -H "Authorization: Bearer $ADMIN" -o "$OUT/agents.json"
python3 -c "
import json,sys
for a in json.load(open('$OUT/agents.json')):
    if a.get('opencode_url') == '$OURL': print(a['id'])
" > "$OUT/held-by.txt"
while read -r old; do
  [[ -n "$old" ]] && curl -s -X DELETE "$API/v1/admin/agents/$old/coding-runtime" \
    -H "Authorization: Bearer $ADMIN" -o /dev/null && echo "  解绑旧占用 Agent=$old"
done < "$OUT/held-by.txt"
curl -fsS -X PATCH "$API/v1/admin/agents/$AGENT/coding-runtime" -H "Authorization: Bearer $ADMIN" \
  -H 'Content-Type: application/json' -d '{"workspace_path":"agent-a","opencode_url":"'"$OURL"'"}' \
  -o "$OUT/bind.json"
curl -fsS "$API/v1/admin/agents/$AGENT/coding-runtime" -H "Authorization: Bearer $ADMIN" -o "$OUT/runtime.json"
echo "  status=$(json "status" < "$OUT/runtime.json") consistency=$(json "workspace_evidence.consistency" < "$OUT/runtime.json")"

echo "== 5 提交编程任务 =="
curl -fsS -X POST "$API/v1/tasks" -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -H "Idempotency-Key: probe-$STAMP" \
  -d '{"agent_id":"'"$AGENT"'","input":{"prompt":"探针：请把这条任务从 Hermes 送到 OpenCode 并回一段说明"},"route":"coding","mode":"async"}' \
  -o "$OUT/task.json"
TASK="$(json "id" < "$OUT/task.json")"
echo "  task=$TASK status=$(json "status" < "$OUT/task.json")"

echo "== 6 轮询终态 =="
for i in $(seq 1 30); do
  sleep 1
  curl -fsS "$API/v1/tasks/$TASK" -H "Authorization: Bearer $KEY" -o "$OUT/final.json"
  STATUS="$(json "status" < "$OUT/final.json")"
  [[ "$STATUS" != "queued" && "$STATUS" != "running" ]] && break
done
echo "  终态=$STATUS（第 $i 次轮询）"
python3 - "$OUT/final.json" <<'PY'
import json, sys
raw = json.load(open(sys.argv[1]))
res = raw.get("result") or {}
print(f"  output_len={len(str(res.get('output') or ''))} backend={res.get('execution_backend')} "
      f"changes={res.get('changes')} warnings={res.get('warnings')}")
PY

echo "== 7 A-4 对照（直接问 OpenCode 侧） =="
python3 - "$TENANT" "$AGENT" "$TASK" "$MOCK" "$OPW" "$OUT" <<'PY'
import hashlib, json, sys, urllib.request
tenant, agent, task, mock, pw, out = sys.argv[1:7]
sid = "ses_" + hashlib.sha256(f"{tenant}\0{agent}\0default".encode()).hexdigest()[:32]
import base64
tok = base64.b64encode(f"opencode:{pw}".encode()).decode()

def get(path):
    req = urllib.request.Request(mock + path, headers={"Authorization": "Basic " + tok})
    return json.load(urllib.request.urlopen(req, timeout=8))

msgs = get(f"/api/session/{sid}/message")
uid = next((m["info"]["id"] for m in msgs if m["info"]["role"] == "user"), None)
aid = next((m["info"]["id"] for m in msgs if m["info"]["role"] == "assistant"), None)
rows = {
    "session_id": sid, "user_message_id": uid, "assistant_message_id": aid,
    "bare": get(f"/session/{sid}/diff"),
    "by_user_message": get(f"/session/{sid}/diff?messageID={uid}") if uid else None,
    "by_assistant_message": get(f"/session/{sid}/diff?messageID={aid}") if aid else None,
}
json.dump(rows, open(f"{out}/diff-probe.json", "w"), ensure_ascii=False, indent=1)
for k in ("bare", "by_user_message", "by_assistant_message"):
    print(f"  {k:22s} -> {len(rows[k] or [])} 项")
PY

echo "== 8 OpenCode 侧调用序列 =="
curl -fsS "$MOCK/__mock/requests?limit=25" -o "$OUT/mock-requests.json"
python3 - "$OUT/mock-requests.json" <<'PY'
import json, sys
for r in json.load(open(sys.argv[1]))["requests"][::-1][:25]:
    print(f"  {r['method']:6} {r['status']} {r['path'][:66]}  {r['detail']}")
PY

echo
echo "== 9 有会话后再读工作区一致性 =="
curl -fsS "$API/v1/admin/agents/$AGENT/coding-runtime" -H "Authorization: Bearer $ADMIN" -o "$OUT/runtime-after.json"
python3 -c "
import json
d=json.load(open('$OUT/runtime-after.json')); e=d['workspace_evidence']
print(f\"  status={d['status']} consistency={e['consistency']}\")
print(f\"  期望目录={e['expected_session_directory']} 实测目录={e['observed_session_directory']}\")
print(f\"  {e['consistency_detail']}\")
"

echo
echo "读数目录：$(pwd)/$OUT"
