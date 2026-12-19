#!/usr/bin/env bash
# 停 demo 栈。默认保留数据卷；加 --purge 才删卷（卷名一律带 demo_ 前缀，碰不到现役栈）。
set -euo pipefail
cd "$(dirname "$0")"

if [[ -f /tmp/hapdemo-page.pid ]]; then
  pid="$(cat /tmp/hapdemo-page.pid)"
  if kill -0 "$pid" 2>/dev/null && tr -d '\0' < "/proc/$pid/cmdline" | grep -q "demo/serve.py"; then
    kill "$pid" && echo "已停演示页服务 pid=$pid"
  fi
  rm -f /tmp/hapdemo-page.pid
fi

if [[ "${1:-}" == "--purge" ]]; then
  docker compose -p hapdemo -f docker-compose.demo.yml --env-file .env.demo down -v
  echo "已停栈并删除 demo_postgres_data / demo_file_storage 卷"
else
  docker compose -p hapdemo -f docker-compose.demo.yml --env-file .env.demo down
  echo "已停栈（数据卷保留，重跑 up.sh 可续用；要清空用 bash down.sh --purge）"
fi

echo "现役栈读数："
docker ps --format '{{.Names}}\t{{.Status}}' | grep -E 'hermes-oc|hapdemo' || echo "（hapdemo 已无容器在跑）"
