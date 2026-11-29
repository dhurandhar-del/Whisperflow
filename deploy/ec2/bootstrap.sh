#!/usr/bin/env bash
# Run on a fresh Amazon Linux 2023 or Ubuntu EC2 host, from a clone of the repo:
#   PUBLIC_ORIGIN=https://main.dXXXX.amplifyapp.com OPENAI_API_KEY=sk-... ./deploy/ec2/bootstrap.sh
# Installs Docker, writes deploy/ec2/.env with generated secrets (first run
# only), and starts the stack. Safe to re-run to pick up new code.
set -euo pipefail
cd "$(dirname "$0")"

if ! command -v docker >/dev/null; then
  if command -v dnf >/dev/null; then
    sudo dnf install -y docker git
    sudo mkdir -p /usr/local/lib/docker/cli-plugins
    arch=$(uname -m)
    sudo curl -fsSL "https://github.com/docker/compose/releases/download/v2.29.7/docker-compose-linux-${arch}" \
      -o /usr/local/lib/docker/cli-plugins/docker-compose
    sudo chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
    sudo curl -fsSL "https://github.com/docker/buildx/releases/download/v0.17.1/buildx-v0.17.1.linux-$( [ "$arch" = aarch64 ] && echo arm64 || echo amd64 )" \
      -o /usr/local/lib/docker/cli-plugins/docker-buildx
    sudo chmod +x /usr/local/lib/docker/cli-plugins/docker-buildx
  else
    curl -fsSL https://get.docker.com | sudo sh
  fi
  sudo systemctl enable --now docker
fi

if [ ! -f .env ]; then
  : "${PUBLIC_ORIGIN:?set PUBLIC_ORIGIN to the Amplify URL}"
  : "${OPENAI_API_KEY:?set OPENAI_API_KEY}"
  ip=$(curl -fsS -H "X-aws-ec2-metadata-token: $(curl -fsS -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60')" \
        http://169.254.169.254/latest/meta-data/public-ipv4)
  gen() { openssl rand -hex 24; }
  umask 077
  cat > .env <<ENV
API_DOMAIN=${API_DOMAIN:-${ip//./-}.sslip.io}
OWNER_DB_PASSWORD=$(gen)
API_DB_PASSWORD=$(gen)
WORKER_DB_PASSWORD=$(gen)
RETRIEVAL_DB_PASSWORD=$(gen)
# demo keeps the identity emulator (fictional users). Use production only with a
# managed identity provider (MM_IDP_EMULATOR=false + issuer/audience/JWKS).
MM_ENV=${MM_ENV:-demo}
MM_PUBLIC_ORIGIN=${PUBLIC_ORIGIN%/}
MM_COOKIE_SECURE=true
MM_IDP_EMULATOR=true
MM_IDP_ISSUER=${PUBLIC_ORIGIN%/}/dev-idp
MM_IDP_AUDIENCE=medimantra
MM_MODEL_PROVIDER=openai
OPENAI_API_KEY=${OPENAI_API_KEY}
MM_PROVIDERS_SIMULATED=true
MM_WEBHOOK_SECRET=$(gen)
ENV
fi

# PROXY=caddy (fresh host: Caddy takes 80/443) or PROXY=nginx (the host
# already runs nginx + certbot; point a server block at 127.0.0.1:8000).
profile=()
[ "${PROXY:-caddy}" = caddy ] && profile=(--profile caddy)
sudo docker compose -f docker-compose.prod.yml --env-file .env "${profile[@]}" up -d --build
echo "API: https://$(grep ^API_DOMAIN= .env | cut -d= -f2)/readyz"
