#!/usr/bin/env bash
# One-time: let GitHub Actions in julsome/tech-news-factory deploy and run the
# pipeline, with no stored keys (Workload Identity Federation).
# Only workflows running from the main branch of this one repo are trusted.
# Run in Cloud Shell:  bash scripts/connect.sh
set -euo pipefail

PROJECT="${PROJECT:-$(gcloud config get-value project 2>/dev/null)}"
REPO="julsome/tech-news-factory"
NUMBER="$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')"
gcloud config set project "$PROJECT" >/dev/null
gcloud services enable iamcredentials.googleapis.com sts.googleapis.com

# New service accounts take a minute to become visible to IAM, so retry.
retry() {
  for i in 1 2 3 4 5 6 7 8 9 10; do
    "$@" --quiet >/dev/null 2>&1 && return 0
    echo "Waiting for new accounts to be ready ($i/10)..."; sleep 15
  done
  "$@" --quiet  # last try shows the error
}

gcloud iam workload-identity-pools describe github --location=global >/dev/null 2>&1 || \
  gcloud iam workload-identity-pools create github --location=global --display-name="GitHub Actions"

gcloud iam workload-identity-pools providers describe github-repo --location=global \
    --workload-identity-pool=github >/dev/null 2>&1 || \
  gcloud iam workload-identity-pools providers create-oidc github-repo --location=global \
    --workload-identity-pool=github --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
    --attribute-condition="assertion.repository == '$REPO' && assertion.ref == 'refs/heads/main'"

DEPLOYER="deployer@$PROJECT.iam.gserviceaccount.com"
gcloud iam service-accounts describe "$DEPLOYER" >/dev/null 2>&1 || \
  gcloud iam service-accounts create deployer --display-name="GitHub Actions deployer"

for role in roles/run.admin roles/cloudbuild.builds.editor roles/artifactregistry.admin \
            roles/storage.admin roles/logging.viewer roles/serviceusage.serviceUsageConsumer \
            roles/cloudscheduler.admin roles/secretmanager.admin roles/apigateway.admin; do
  retry gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$DEPLOYER" \
    --role="$role" --condition=None
done
# Deployer may run services and jobs as the pipeline account.
retry gcloud iam service-accounts add-iam-policy-binding "pipeline@$PROJECT.iam.gserviceaccount.com" \
  --member="serviceAccount:$DEPLOYER" --role=roles/iam.serviceAccountUser
# Cloud Build (source deploys) runs as the default compute account.
COMPUTE="$NUMBER-compute@developer.gserviceaccount.com"
for role in roles/cloudbuild.builds.builder roles/artifactregistry.writer roles/storage.objectViewer roles/logging.logWriter; do
  retry gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$COMPUTE" \
    --role="$role" --condition=None
done
retry gcloud iam service-accounts add-iam-policy-binding "$COMPUTE" \
  --member="serviceAccount:$DEPLOYER" --role=roles/iam.serviceAccountUser

# GitHub workflows from this repo may act as the deployer.
retry gcloud iam service-accounts add-iam-policy-binding "$DEPLOYER" --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/$NUMBER/locations/global/workloadIdentityPools/github/attribute.repository/$REPO"

echo
echo "Done. Send a screenshot of this line back in the thread:"
echo "PROJECT_NUMBER=$NUMBER"
