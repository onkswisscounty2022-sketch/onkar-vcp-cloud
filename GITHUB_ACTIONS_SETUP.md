# GitHub Actions deployment

Every push to `main` authenticates to Google Cloud through Workload Identity Federation and runs `deploy/deploy.sh`. No JSON service-account key is stored in GitHub.

The workflow uses:

- Project: `project-a8446c31-7279-4456-bbf`
- Region: `asia-south1`
- Pool: `github-actions-pool`
- Provider: `github-actions`
- Deployer: `github-actions-deployer`

The VCP job uses BigQuery for durable state and Secret Manager for delivery credentials. Confirm the existing `gmail-app-password` and `discord-webhook-url` secrets exist in the project before the first deployment.
