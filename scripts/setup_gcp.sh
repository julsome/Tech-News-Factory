#!/usr/bin/env bash
# One-time Google Cloud setup for Tech News Factory.
# Run it in Cloud Shell (https://shell.cloud.google.com), signed in as yourself:
#   git clone https://github.com/julsome/tech-news-factory && cd tech-news-factory
#   bash scripts/setup_gcp.sh
set -euo pipefail

REGION=us-central1
PROJECT="${PROJECT:-tech-news-factory-$(( RANDOM % 9000 + 1000 ))}"

BILLING_ID="${BILLING_ID:-$(gcloud billing accounts list --filter=open=true --format='value(name)' | head -1)}"
BILLING_ID="${BILLING_ID#billingAccounts/}"
if [[ -z "$BILLING_ID" ]]; then
  echo "No open billing account found. Create one at https://console.cloud.google.com/billing first." >&2
  exit 1
fi
echo "Project: $PROJECT   Billing account: $BILLING_ID"

gcloud projects describe "$PROJECT" >/dev/null 2>&1 || gcloud projects create "$PROJECT" --name="Tech News Factory"
gcloud billing projects link "$PROJECT" --billing-account="$BILLING_ID"
gcloud config set project "$PROJECT"

gcloud services enable \
  run.googleapis.com cloudscheduler.googleapis.com firestore.googleapis.com \
  secretmanager.googleapis.com storage.googleapis.com aiplatform.googleapis.com \
  apigateway.googleapis.com servicecontrol.googleapis.com servicemanagement.googleapis.com \
  artifactregistry.googleapis.com cloudbuild.googleapis.com billingbudgets.googleapis.com

# Budget of $20 for this project only, with email alerts at $15 (75%) and $20 (100%).
gcloud billing budgets create --billing-account="$BILLING_ID" \
  --display-name="Tech News Factory" --budget-amount=20USD \
  --filter-projects="projects/$PROJECT" \
  --threshold-rule=percent=0.75 --threshold-rule=percent=1.0

gcloud firestore databases create --location="$REGION" 2>/dev/null || echo "Firestore already exists"
gcloud firestore fields ttls update expires_at --collection-group=fetch_cache --enable-ttl --async

gcloud storage buckets create "gs://$PROJECT-raw" "gs://$PROJECT-issues" \
  --location="$REGION" --uniform-bucket-level-access 2>/dev/null || echo "Buckets already exist"

# Service account the pipeline runs as.
SA=pipeline@$PROJECT.iam.gserviceaccount.com
gcloud iam service-accounts describe "$SA" >/dev/null 2>&1 || \
  gcloud iam service-accounts create pipeline --display-name="Tech News Factory pipeline"
for role in roles/aiplatform.user roles/datastore.user roles/storage.objectAdmin \
            roles/secretmanager.secretAccessor roles/run.invoker; do
  gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$SA" \
    --role="$role" --condition=None --quiet >/dev/null
done

cat <<DONE

Done. Project: $PROJECT
Next: enable Claude Sonnet and Claude Haiku in Model Garden:
  https://console.cloud.google.com/vertex-ai/model-garden?project=$PROJECT
Then send the project id ($PROJECT) back in the thread.
DONE
