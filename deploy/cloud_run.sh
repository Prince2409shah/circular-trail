#!/usr/bin/env bash
# Puts CircularTrail on Google Cloud Run, or updates it. Safe to run again.
# Run it in Google Cloud Shell, see docs/DEPLOYMENT.md:   bash deploy/cloud_run.sh
set -euo pipefail
cd "$(dirname "$0")/.."

REGION=asia-southeast1 # Singapore, next to the database
NAME=circulartrail
IMAGES=cloud-run-source-deploy # the image store that "gcloud run deploy --source" uses

project=$(gcloud config get-value project 2>/dev/null)
if [ -z "$project" ] || [ "$project" = "(unset)" ]; then
  echo "First choose your project:  gcloud config set project YOUR_PROJECT_ID"; exit 1
fi
if [ ! -f data/index/meta.json ]; then
  echo "The search index is missing. Make server.tgz again with deploy/pack.py on the laptop."; exit 1
fi
number=$(gcloud projects describe "$project" --format='value(projectNumber)')
site="$NAME-$number.$REGION.run.app"
app="$NAME-app@$project.iam.gserviceaccount.com"
read -rp "Put CircularTrail into the project '$project'? Type yes: " answer
[ "$answer" = yes ] || exit 1

echo "== Switching on the Google services"
gcloud services enable compute.googleapis.com iam.googleapis.com \
  cloudresourcemanager.googleapis.com run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com
# The app gets an account of its own that may read its three secrets and nothing else.
gcloud iam service-accounts describe "$app" >/dev/null 2>&1 ||
  gcloud iam service-accounts create "$NAME-app" --display-name="CircularTrail app"
gcloud projects add-iam-policy-binding "$project" --condition=None --quiet >/dev/null \
  --member="serviceAccount:$number-compute@developer.gserviceaccount.com" --role=roles/run.builder

# Secrets go through a pipe, so they are never on a command line or in the history.
exists() { gcloud secrets versions describe latest --secret="$1" >/dev/null 2>&1; }
save() { # name, value
  gcloud secrets describe "$1" >/dev/null 2>&1 ||
    gcloud secrets create "$1" --replication-policy=automatic
  printf '%s' "$2" | gcloud secrets versions add "$1" --data-file=- >/dev/null
  local try
  for try in 1 2 3 4 5; do # a new account is not known everywhere at once
    gcloud secrets add-iam-policy-binding "$1" --member="serviceAccount:$app" \
      --role=roles/secretmanager.secretAccessor >/dev/null 2>&1 && return
    sleep 5
  done
  echo "Could not let the app read $1. Run this again."; exit 1
}
if ! exists ct-postgres-url; then
  read -rsp "Neon connection string (not shown): " url; echo
  case "$url" in
    postgresql://*sslmode=require* | postgresql://*sslmode=verify-full*) ;;
    *) echo "It must start with postgresql:// and contain sslmode=require. Copy it again."; exit 1 ;;
  esac
  save ct-postgres-url "$url"
fi
if ! exists ct-gemini-key; then
  read -rsp "Gemini API key (not shown): " key; echo
  [ -n "$key" ] || { echo "No key was given. Run this again."; exit 1; }
  save ct-gemini-key "$key"
fi
if ! exists ct-password-hash; then
  read -rsp "Choose a password for the page, at least 12 characters (not shown): " first; echo
  read -rsp "The same again: " second; echo
  if [ "$first" != "$second" ] || [ ${#first} -lt 12 ]; then
    echo "The two are different or too short. Run this again."; exit 1
  fi
  # The same hash as src/circulartrail/api/login.py makes. Only the hash leaves this window.
  save ct-password-hash "$(printf '%s' "$first" | python3 -c '
import hashlib, secrets, sys
salt = secrets.token_bytes(16)
key = hashlib.scrypt(sys.stdin.buffer.read(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26, dklen=32)
print(f"scrypt:{salt.hex()}:{key.hex()}", end="")')"
fi

echo "== Building the image and starting the app (10 minutes or more the first time)"
# One copy at most, and none while nobody visits: that keeps the cost near zero.
# --no-invoker-iam-check: anybody may reach the app, and the app's own login decides. New Google
# accounts often forbid the older way, --allow-unauthenticated.
gcloud run deploy "$NAME" --source . --region "$REGION" --service-account "$app" \
  --no-invoker-iam-check --port 8000 --cpu 1 --memory 2Gi --cpu-boost \
  --min-instances 0 --max-instances 1 --concurrency 20 --timeout 300 --quiet \
  --set-env-vars "^@^CT_ALLOW_PAID_LLM_CALLS=false@CT_API_HTTPS=true@CT_API_BEHIND_PROXY=true@CT_API_HOSTS=[\"$site\"]" \
  --set-secrets "CT_POSTGRES_URL=ct-postgres-url:latest,CT_GEMINI_API_KEY=ct-gemini-key:latest,CT_API_PASSWORD_HASH=ct-password-hash:latest"

echo "== Keeping only the newest two images, because storage above 0.5 GB costs money"
cat >/tmp/cleanup.json <<'EOF'
[{"name": "old", "action": {"type": "Delete"}, "condition": {"tagState": "any", "olderThan": "1d"}},
 {"name": "newest", "action": {"type": "Keep"}, "mostRecentVersions": {"keepCount": 2}}]
EOF
gcloud artifacts repositories set-cleanup-policies "$IMAGES" --location "$REGION" \
  --policy /tmp/cleanup.json --no-dry-run >/dev/null

echo "== Loading the RBI pages into Neon"
image=$(gcloud run services describe "$NAME" --region "$REGION" \
  --format='value(spec.template.spec.containers[0].image)')
gcloud run jobs deploy "$NAME-ingest" --image "$image" --region "$REGION" --service-account "$app" \
  --cpu 1 --memory 2Gi --max-retries 0 --task-timeout 15m --quiet \
  --command python --args=-m,circulartrail.ingestion.cli,ingest \
  --set-secrets "CT_POSTGRES_URL=ct-postgres-url:latest"
gcloud run jobs execute "$NAME-ingest" --region "$REGION" --wait

echo "Ready: https://$site"
