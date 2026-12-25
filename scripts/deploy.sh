#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
CKPT=/opt/pneumovision/checkpoints/vit_B_s42.pt
DOMAIN="${DOMAIN:-}"

if [ ! -f "$CKPT" ]; then
  echo "Checkpoint not found at $CKPT. Run scripts/fetch_checkpoint.sh first."
  exit 1
fi

git pull --ff-only || true
docker build -t pneumovision:latest .
docker rm -f pneumovision caddy 2>/dev/null || true
docker network create web 2>/dev/null || true

if [ -n "$DOMAIN" ]; then
  docker run -d --name pneumovision --restart unless-stopped --network web \
    -v /opt/pneumovision/checkpoints:/app/checkpoints:ro \
    pneumovision:latest
  docker run -d --name caddy --restart unless-stopped --network web \
    -p 80:80 -p 443:443 -v caddy_data:/data -v caddy_config:/config \
    caddy:2 caddy reverse-proxy --from "$DOMAIN" --to pneumovision:8000
  URL="https://$DOMAIN"
else
  docker run -d --name pneumovision --restart unless-stopped --network web \
    -p 80:8000 \
    -v /opt/pneumovision/checkpoints:/app/checkpoints:ro \
    pneumovision:latest
  URL="http://localhost"
fi

echo "Waiting for the model to load..."
for i in $(seq 1 60); do
  if docker exec pneumovision curl -fs http://localhost:8000/api/health >/dev/null 2>&1; then
    docker exec pneumovision curl -s http://localhost:8000/api/health; echo
    echo "Running. Open $URL (or the instance public IP)."
    exit 0
  fi
  sleep 3
done
echo "The app did not become healthy. Check: docker logs pneumovision"
exit 1
