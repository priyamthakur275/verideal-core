# FolioProof: AWS Deployment Guide (Searce AWS sandbox guardrails)

> Target customer: AU Small Finance Bank, Treasury / Equity Capital Markets (IPO Desk)
> Internal package: `verideal/` (`verideal.app:app`). Product name: FolioProof.
> Scope: Finale sandbox deployment (USD 100 AWS credit) and the production path beyond it.

This guide follows AU Bank's Searce AWS User Manual guardrails. Where a figure is an estimate and not a measurement, it says so.

---

## 1. Guardrail compliance at a glance

| Searce guardrail | How FolioProof complies |
|---|---|
| Region `ap-south-1` (Mumbai) only | Every command below passes `--region ap-south-1`; no other region is used |
| AWS IAM Identity Center SSO + MFA via the team access portal; `TeamDeveloper` permission set; IAM users, access keys and console passwords are blocked; no root access | Operator access uses `aws configure sso` (SSO region `ap-south-1`, role `TeamDeveloper`) and `aws sso login`; `aws sts get-caller-identity` must show `AWSReservedSSO_TeamDeveloper`. No IAM user or access key is created. The running service uses an IAM role (App Runner instance role or ECS task role) with only the S3 and Parameter Store permissions it needs |
| Serverless / Fargate / App Runner, or EC2 `t2/t3/t3a/t4g/m5/m6i/c5` (large/xlarge) | Sandbox runs on AWS App Runner (1 vCPU / 2 GB). ECS Fargate is the production option. No EC2 is needed |
| RDS `db.t3` / `db.t4g` only | `db.t4g.micro` (Single-AZ in sandbox, Multi-AZ in production) |
| No NAT Gateway | Not used. Sandbox needs no outbound call (`offline_stub` is the default). Fargate tasks that call an LLM run in a public subnet with a public IP and a security group that allows outbound 443 only; App Runner has managed egress |
| No OpenSearch Serverless, no EKS, no provisioned Bedrock throughput | None used. LLM calls go to an OpenAI-compatible or in-bank endpoint, or run as `offline_stub` |
| Secrets in Systems Manager Parameter Store (SecureString) or Secrets Manager | `VERIDEAL_LLM_API_KEY` and `DATABASE_URL` are injected from Parameter Store SecureString or Secrets Manager; never in the image or in git |
| Private S3 with pre-signed URLs | Buckets have Block Public Access on; deliverables (`.xlsx`, `.docx`, `.pdf`, audit CSV) are served through short-lived pre-signed URLs |
| `Owner` and `Project` tags | Every resource is tagged `Owner=<team lead email>` and `Project=FolioProof-AUreka2026` |
| USD 100 team budget (`Team-Budget-100USD`, alerts at 15/30/50/80/90%, block at 100%) | Plan to finish under USD 90, as the guide advises; billing lags by hours. See section 5 |
| Use synthetic or public data only | Only Tonbo's public filings and labelled synthetic exposure inputs go into the sandbox. The licensed CRISIL file and any AU-internal file stay out of the image (`.dockerignore`) and out of the account |
| Restricted network access | Inbound only on HTTPS 443; no SSH, RDP or database port open to `0.0.0.0/0`; Session Manager instead of SSH |
| Short CloudWatch log retention | Log groups set to 7 days |

---

## 2. Architecture

FolioProof runs as a FastAPI container (`python:3.13-slim` with PyMuPDF, pdfplumber, Tesseract `eng+hin` and LibreOffice Calc) with two persistence modes:

- **Sandbox / pilot mode:** SQLite in WAL mode (`VERIDEAL_STATE_DB=/app/out/verideal_state.db`) and the deterministic `offline_stub` narrative provider. Single instance.
- **Production mode:** `DATABASE_URL=postgresql://...` switches to `PostgresStateStore` on Amazon RDS; several tasks can run side by side.

```mermaid
flowchart LR
    U["AU analysts and checkers"] -->|"HTTPS + bank SSO proxy (production)"| APP["AWS App Runner or ECS Fargate\nFolioProof container"]
    APP -->|"DATABASE_URL via Secrets Manager"| RDS["RDS PostgreSQL db.t4g.micro\n(production; sandbox uses SQLite)"]
    APP -->|"IAM role, SSE-KMS, private bucket"| S3["Amazon S3\nfilings, snapshots, deliverables\n(pre-signed URLs only)"]
    APP -->|"IAM role"| SSM["Parameter Store SecureString\nor Secrets Manager"]
    APP -.->|"optional HTTPS, bearer header"| LLM["OpenAI-compatible API or in-bank LLM\n(fallback: offline_stub)"]
    APP --> CW["CloudWatch Logs and /health alarm"]
```

### Security and governance controls
1. **Authentication:** in production set `VERIDEAL_ALLOW_DEMO_ROLE_SWITCH=0`. The bank's reverse proxy authenticates users and injects `X-Auth-User` and `X-Auth-Role` (`MAKER`, `CHECKER`, `VIEWER`); client-supplied `X-User` / `X-Role` headers are rejected or ignored. IAM Identity Center covers AWS console and CLI access for operators; it is separate from application login.
2. **Roles:** `VIEWER` is read-only and confidential values return `MASKED` or HTTP 403. `MAKER` ingests files and drafts. `CHECKER` verifies, corrects and approves; a maker cannot approve their own package (HTTP 403).
3. **Data isolation:** `.gitignore` and `.dockerignore` exclude `.env`, `data/confidential/`, `data/au/` and `data/au_internal/`, so licensed rating text and AU's CME book are never baked into an image or committed.
4. **Audit trail:** every ingestion, overlay, comment, draft, approval and regeneration appends a SHA-256 hash-chained event; `GET /health` reports `audit_chain_valid`.

---

## 3. LLM provider switch (optional)

`OpenAICompatibleClient` in `verideal/llm_narrator.py` supports any `/v1/chat/completions` endpoint with bearer-token auth (never in the URL), temperature 0, retry/backoff on 429/502/503/504, and a post-generation number and recommendation guard.

```bash
VERIDEAL_LLM_PROVIDER=openai_compatible
VERIDEAL_LLM_BASE_URL=https://api.openai.com/v1   # or an in-bank gateway
VERIDEAL_LLM_MODEL=gpt-4o-mini
VERIDEAL_LLM_API_KEY=<from Parameter Store or Secrets Manager>
VERIDEAL_LLM_FALLBACK=offline_stub
```

All arithmetic stays in Python `Decimal` and live Excel formulas; the LLM only drafts prose from cited facts. If the key is absent or the endpoint is unreachable, the service falls back to `offline_stub`, which needs no outbound network and so no NAT.

---

## 4. Measured performance (from the repository)

- Cold parse of the 554-page Tonbo RHP: 48.28 s in the latest scorecard run (`bench/rubric_scorecard.md`) and 58.1 s in an earlier run (`bench/real_rhp_result.json`); cached re-parse about 2 s end to end. Peak RSS about 300 MB, so 2 GB of memory leaves wide headroom.
- Per-IPO LLM cost (measured token counts, FX 1 USD = INR 85): INR 0.23 on gemini-3.5-flash-lite, INR 0.34 on gpt-4o-mini, INR 5.66 on gpt-4o, zero on local Ollama or `offline_stub` (`bench/rubric_scorecard.md`).
- Concurrency: SQLite WAL (`busy_timeout=5000`, serialized writes) for one instance; PostgreSQL for several.

---

## 5. Budget plan (USD 100 team budget)

Figures below are list-price estimates for `ap-south-1`, not measurements. Check them in the AWS Pricing Calculator before use.

| Component | Sandbox choice | Estimate per month |
|---|---|---:|
| Compute | App Runner 1 vCPU / 2 GB, paused when idle | USD 15 - 25 |
| Database | SQLite on the instance (no RDS) | USD 0 |
| Storage | S3 Standard, a few GB, Block Public Access on | about USD 1 |
| Secrets | Parameter Store SecureString (standard tier) | USD 0 |
| Logs | CloudWatch, 7-day retention | under USD 1 |
| LLM | `offline_stub` default | USD 0 |
| **Total** | | **about USD 16 - 28** |

The finale needs the service for days, not a month, so expected spend is a fraction of this. If the demo needs PostgreSQL, add `db.t4g.micro` Single-AZ (about USD 14 per month) and stop it after each session. A load balancer, a NAT Gateway or public IPv4 addresses on idle resources each bill hourly, so the sandbox uses none of them.

How the team controls spend:
- One named cost owner checks `Billing and Cost Management > Budgets > Team-Budget-100USD` at least twice a day and shares the number.
- Act on the organisers' alerts: at USD 30 review running resources; at USD 50 agree what is essential; at USD 80 stop everything non-essential; treat USD 90 as the real limit.
- Pause the App Runner service (and stop RDS, if used) at the end of every session.
- Never create a NAT Gateway, an OpenSearch Serverless collection, an EKS cluster, provisioned Bedrock throughput, Reserved Instances or Savings Plans.

Production sizing (outside the sandbox, at AU's discretion): 2 Fargate tasks, RDS `db.t4g.micro` Multi-AZ, S3 with Object Lock, behind the bank's SSO proxy; estimated USD 94 - 131 per month at about 10 IPO evaluations per month.

### Cleanup checklist (before the final presentation, or when the organisers ask)
- [ ] Code and docs pushed to the GitHub repository; demo outputs exported
- [ ] App Runner service deleted (or ECS service and task definitions, if used)
- [ ] ECR repository and images deleted
- [ ] RDS instance deleted without a final snapshot (if one was created)
- [ ] S3 buckets emptied and deleted
- [ ] Parameter Store parameters and Secrets Manager secrets holding keys deleted
- [ ] CloudWatch log groups deleted
- [ ] No NAT Gateway, load balancer or Elastic IP left
- [ ] Next day: spend in Budgets has stopped growing

Support goes through the Searce organisers (AU AI-Hackathon chat, 10 AM to 6 PM), not AWS Support. If a key is ever exposed, tell the organisers at once, mark it urgent and remove it from Git history.

---

## 6. Deploy commands (SSO, `ap-south-1`)

```bash
# 0. Sign in with IAM Identity Center (MFA); no access keys
#    Start URL: the team access portal from the organisers; SSO region ap-south-1; role TeamDeveloper
aws configure sso --profile folioproof
aws sso login --profile folioproof
aws sts get-caller-identity --profile folioproof   # role must start with AWSReservedSSO_TeamDeveloper
export AWS_PROFILE=folioproof AWS_REGION=ap-south-1

# 1. Container registry
aws ecr create-repository --repository-name folioproof --region ap-south-1 \
  --tags Key=Owner,Value=<team-lead-email> Key=Project,Value=FolioProof-AUreka2026
aws ecr get-login-password --region ap-south-1 | docker login --username AWS --password-stdin ACCOUNT_ID.dkr.ecr.ap-south-1.amazonaws.com
docker build --platform linux/amd64 -t folioproof:latest .
docker tag folioproof:latest ACCOUNT_ID.dkr.ecr.ap-south-1.amazonaws.com/folioproof:latest
docker push ACCOUNT_ID.dkr.ecr.ap-south-1.amazonaws.com/folioproof:latest

# 2. Secrets (SecureString, never in the image)
aws ssm put-parameter --name /folioproof/llm_api_key --type SecureString --value '<key>' \
  --tags Key=Owner,Value=<team-lead-email> Key=Project,Value=FolioProof-AUreka2026

# 3. App Runner service (1 vCPU / 2 GB, health check /health), tagged Owner and Project,
#    runtime variables: VERIDEAL_LLM_PROVIDER, VERIDEAL_LLM_FALLBACK=offline_stub,
#    and VERIDEAL_ALLOW_DEMO_ROLE_SWITCH=0 once a bank SSO proxy is in front.

# 4. Log retention
aws logs put-retention-policy --log-group-name <app-runner-log-group> --retention-in-days 7
```

Local run and the Render demo remain available:

```bash
docker compose up --build -d
curl -s http://localhost:8000/health | python3 -m json.tool
```

Render (Free Tier, Singapore) hosts the public demo at https://folioproof-7ums.onrender.com using `render.yaml` and the same Dockerfile. It is a demo host, not an AU-approved environment.
