#!/usr/bin/env bash
# 起 demo 栈。只影响 project=hapdemo 的容器与 demo/.env.demo，现役 hermes-oc 容器不动。
set -euo pipefail
cd "$(dirname "$0")"

ENV_FILE=".env.demo"
PAGE_PORT="${DEMO_PAGE_PORT:-18081}"

if [[ ! -f "$ENV_FILE" ]]; then
  (
    umask 077
    cat > "$ENV_FILE" <<EOF
# demo 专用，值由 up.sh 首次运行时随机生成；仅绑定 127.0.0.1，不进版本库。
POSTGRES_PASSWORD=$(head -c 24 /dev/urandom | base64 | tr -d '/+=')
ADMIN_API_KEY=hk_demo_$(head -c 18 /dev/urandom | base64 | tr '/+' '_-' | tr -d '=')
OPENCODE_PASSWORD=oc_demo_$(head -c 18 /dev/urandom | base64 | tr '/+' '_-' | tr -d '=')
DEMO_API_PORT=18811
DEMO_POSTGRES_PORT=15444
DEMO_REDIS_PORT=6390
DEMO_MOCK_PORT=18891
DEMO_PAGE_PORT=$PAGE_PORT
CORS_ALLOWED_ORIGINS=http://127.0.0.1:$PAGE_PORT,http://localhost:$PAGE_PORT
OPENCODE_MODEL=hermes/gpt-4.1
OPENCODE_RUNTIME_HOSTS=opencode-mock
MOCK_SCENARIO=normal
MOCK_STRICT_A4=true
MOCK_VCS=none
EOF
  )
  chmod 600 "$ENV_FILE"
  echo "已生成 $ENV_FILE（权限 $(stat -c %a "$ENV_FILE")）"
fi

mkdir -p workspaces/agent-a workspaces/agent-b
# 容器内 api 以 uid 10001 运行，需要穿越并 stat 工作区子目录，否则绑定接口会报「路径不存在」
chmod 755 workspaces workspaces/agent-a workspaces/agent-b
touch workspaces/agent-a/.gitkeep workspaces/agent-b/.gitkeep

for port in 18811 15444 6390 18891 "$PAGE_PORT"; do
  if ss -ltn 2>/dev/null | grep -q ":$port "; then
    echo "端口 $port 已被占用，先腾出来或改 $ENV_FILE 里的端口" >&2
    exit 1
  fi
done

for image in "${DEMO_API_IMAGE:-hermes-oc-api:latest}" "${DEMO_WORKER_IMAGE:-hermes-oc-worker:latest}" python:3.12-slim; do
  docker image inspect "$image" >/dev/null 2>&1 || { echo "本机没有镜像 $image" >&2; exit 1; }
done

# --force-recreate：mock 以单文件 bind mount 进容器，容器钉住旧 inode，
# 只 restart 不会读到改过的源码，必须重建容器。
docker compose -p hapdemo -f docker-compose.demo.yml --env-file "$ENV_FILE" up -d --wait --force-recreate
PAGE_PORT="$(grep -m1 '^DEMO_PAGE_PORT=' "$ENV_FILE" | cut -d= -f2)"
DEMO_PAGE_PORT="$PAGE_PORT" python3 serve.py > /tmp/hapdemo-page.log 2>&1 &
echo $! > /tmp/hapdemo-page.pid

echo
echo "页面      http://127.0.0.1:$PAGE_PORT/"
echo "Hermes    http://127.0.0.1:18811/docs"
echo "凭据      见 $(pwd)/$ENV_FILE 的 ADMIN_API_KEY 与 OPENCODE_PASSWORD（本机演示专用）"
echo "现役栈    docker ps --format '{{.Names}}' | grep hermes-oc  # 应仍在跑"
