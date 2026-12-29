#!/usr/bin/env bash
# Sets CircularTrail up on a fresh Ubuntu server, or updates it. Safe to run again.
#   bash deploy/setup.sh
set -euo pipefail
cd "$(dirname "$0")"

if ! command -v docker >/dev/null; then
  echo "== Installing Docker from Ubuntu"
  sudo apt-get update -q
  sudo apt-get install -yq docker.io docker-compose-v2 docker-buildx
fi
compose() { sudo docker compose "$@"; }

if [ ! -f .env ]; then
  read -rp "Public IP address of this server: " ip
  # sslip.io is a free name service: 1-2-3-4.sslip.io always points to 1.2.3.4.
  site="${ip//./-}.sslip.io"
  read -rp "Web address [$site]: " own
  read -rsp "Gemini API key (not shown, Enter for none): " key
  echo
  umask 077 # only you can read the file
  cat >.env <<EOF
SITE=${own:-$site}
POSTGRES_PASSWORD=$(openssl rand -hex 24)
GEMINI_API_KEY=$key
PASSWORD_HASH=
EOF
fi

echo "== Building (about 5 to 15 minutes the first time)"
compose build
if grep -q '^PASSWORD_HASH=$' .env; then
  echo "== Choose the password for the web page"
  read -rsp "Password, at least 12 characters (not shown): " first; echo
  read -rsp "The same again: " second; echo
  if [ "$first" != "$second" ] || [ ${#first} -lt 12 ]; then
    echo "The two are different or too short. Run this again."; exit 1
  fi
  line=$(printf '%s\n%s\n' "$first" "$second" |
    compose run --rm -T --no-deps app python -m circulartrail.api.login 2>/dev/null | tail -1)
  case "$line" in
    CT_API_PASSWORD_HASH=scrypt:*) sed -i "s/^PASSWORD_HASH=.*/PASSWORD_HASH=${line#*=}/" .env ;;
    *) echo "No password was set. Run this again."; exit 1 ;;
  esac
fi

echo "== Loading the RBI pages and building the search index"
compose up -d postgres qdrant
compose run --rm app python -m circulartrail.ingestion.cli ingest
compose run --rm app python -m circulartrail.retrieval.cli index

echo "== Starting"
compose up -d
echo "Ready: https://$(sed -n 's/^SITE=//p' .env)"
