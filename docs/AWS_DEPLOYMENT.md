# FolioProof — AWS Production Deployment, ChatGPT API Switch & Cost Optimisation Blueprint

> **Target Customer:** AU Small Finance Bank — Treasury / Equity Capital Markets (IPO Desk)  
> **Internal Package:** `verideal/` (`verideal.app:app`) · **Product Name:** FolioProof  
> **Scope:** Hackathon Finale Cloud Deployment, Enterprise AWS Architecture, Security/RBAC, Scalability & Cost Optimisation

---

## 1. Architecture Overview (Pilot vs. Production AWS)

FolioProof runs as a stateless-ready FastAPI container (`python:3.13-slim` + PyMuPDF + pdfplumber + Tesseract `eng+hin` + LibreOffice Calc) with two persistence modes:

- **Zero-Config Hackathon / Pilot Mode:** SQLite in WAL mode (`VERIDEAL_STATE_DB=/app/out/verideal_state.db`) and `offline_stub` deterministic narrative fallback when no LLM key is set.
- **Enterprise AU Bank Production Mode (AWS `ap-south-1` Mumbai):**

```mermaid
flowchart LR
    U["AU Bank Analysts & IC Checkers"] -->|"TLS 1.3 + Bank SSO / SAML2 / OIDC"| ALB["AWS ALB / Cognito / Bank IdP Proxy<br/>Injects X-Auth-User & X-Auth-Role"]
    ALB -->|"Private VPC + VERIDEAL_ALLOW_DEMO_ROLE_SWITCH=0"| ECS["Amazon ECS Fargate / AWS App Runner<br/>FolioProof Container (Python 3.13 + Tesseract + LibreOffice)"]
    ECS -->|"DATABASE_URL (TLS + IAM/Secrets)"| RDS["Amazon RDS PostgreSQL<br/>(Multi-AZ / Encrypted KMS)<br/>Overlays, Comments, SHA-256 Audit Chain"]
    ECS -->|"boto3 / VPC Gateway Endpoint"| S3["Amazon S3 (SSE-KMS + Versioning + Object Lock)<br/>RHP PDFs, Snapshots, .xlsx / .docx / .csv Deliverables"]
    ECS -->|"VPC Endpoint"| SM["AWS Secrets Manager<br/>DB Credentials & LLM API Keys"]
    ECS -->|"HTTPS + Header Auth (Optional)"| LLM["ChatGPT / OpenAI-Compatible API<br/>or In-Bank Private LLM Gateway<br/>(Auto fallback -> offline_stub)"]
    ECS --> CW["CloudWatch Logs & Alarms (/health)"]
```

### Security & Governance Controls
1. **SSO Reverse-Proxy Authentication:** Set `VERIDEAL_ALLOW_DEMO_ROLE_SWITCH=0` in production. The bank's ALB / OIDC / SAML2 reverse proxy authenticates users and injects `X-Auth-User` and `X-Auth-Role` (`MAKER`, `CHECKER`, `VIEWER`). Client-supplied `X-User` / `X-Role` headers are rejected (HTTP `401`) or ignored when SSO headers are present.
2. **RBAC & Confidentiality Masking:**
   - `VIEWER`: read-only; all `CONFIDENTIAL` document values, original values, notes, field comments, and confidential PDF pages return `"MASKED"` or HTTP `403`.
   - `MAKER`: ingests PDFs & time-stamped public snapshots, drafts/edits IC Note narratives, adds comments, marks packages prepared.
   - `CHECKER`: verifies/corrects field overlays (source records remain immutable), resolves conflicts, adds comments, approves packages (**Maker == Checker self-approval strictly blocked with HTTP `403`**).
3. **Network & Data Isolation:**
   - `.dockerignore` and `.gitignore` strictly exclude `.env`, `data/confidential/`, `data/au/`, and `data/au_internal/` so licensed rating rationales and CME exposure books are never baked into container images or git history.
   - All S3 buckets enforce **SSE-KMS** encryption, **Block Public Access**, and **S3 Object Lock (Governance/Compliance)** for immutable audit trail CSV and signed-off IC Note `.docx`/`.xlsx` archives.
4. **Tamper-Evident Audit Trail:** Every ingestion, overlay, comment, narrative draft, approval, and regeneration appends a SHA-256 hash-chained `AuditEvent`. `GET /health` continuously reports `audit_chain_valid` (`status: "degraded"` if tampered).

---

## 2. One-Line Switch to ChatGPT API (or Private In-Bank LLM)

FolioProof ships with `OpenAICompatibleClient` in `verideal/llm_narrator.py` supporting any `/v1/chat/completions` endpoint with bearer-token header auth (never in URLs), temperature `0`, retry/backoff on `429/502/503/504`, and a strict post-generation **Number + Recommendation Guard** (`validate()`):

```bash
# 1-line provider switch to OpenAI ChatGPT API (set in AWS Secrets Manager / ECS Task Env)
VERIDEAL_LLM_PROVIDER=openai_compatible
VERIDEAL_LLM_BASE_URL=https://api.openai.com/v1
VERIDEAL_LLM_MODEL=gpt-4o-mini
VERIDEAL_LLM_API_KEY=sk-...          # or OPENAI_API_KEY; never baked into image
VERIDEAL_LLM_FALLBACK=offline_stub   # graceful deterministic fallback if API key absent or endpoint unreachable
```

- **Zero-Math / Zero-Hallucination Guarantee:** Even when ChatGPT API is enabled, **all arithmetic stays in Python `Decimal` and live Excel formulas**. The LLM only drafts section prose from cited JSON facts, and every output number is checked against the section's cited facts (`BLOCKED` after 1 retry if any invented number or recommendation phrase such as *"invest"*, *"subscribe"*, or *"recommend"* appears).
- **In-Bank Private Gateway / Azure OpenAI:** Change only `VERIDEAL_LLM_BASE_URL` (e.g., an internal vLLM or Azure OpenAI gateway inside AU Bank's VPC) with zero code changes.

---

## 3. Production Readiness, Scalability & Startup Performance

Measured benchmarks from the repository (`bench/real_rhp_result.json`, `bench/scale_result.json`, `out/eval/scorecard.json`):
- **554-Page Real Tonbo RHP Cold Parse:** `58.1 s` total (`0.42 s` rule extraction, `299.6 MB` peak RSS, `940` tables, `3` OCR pages).
- **554-Page Stress Benchmark:** `25.0 pages/sec`, `146.9 MB` peak RSS, **`0.01 s` cached re-parse**.
- **End-to-End Pipeline (cached parse + 8 domains + 4 deliverables + LibreOffice recalc):** `0.46 s`.
- **Container Cold Start (<10 s):** `Dockerfile` pre-warms `VERIDEAL_PARSE_CACHE_DIR=/app/.parse_cache` for public baseline filings at image build time; local import + initialization completes in **~1.1 s**, well under the 10-second cloud startup probe budget.
- **Database Concurrency:**
  - Local / Single-Instance Docker: SQLite with `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`, and thread-safe RLock transaction serialization (`BEGIN IMMEDIATE`).
  - Horizontal Multi-Task ECS Fargate: Set `DATABASE_URL=postgresql://...` to switch automatically to `PostgresStateStore` backed by Amazon RDS PostgreSQL.

---

## 4. Concrete Monthly & Per-IPO Cost Optimisation Breakdown (AU Bank, `ap-south-1` Mumbai)

Assumptions for AU Bank IPO Desk: **25 active working days/month**, **8–10 IPO evaluations/month** (~100 IPOs/year), **10–15 concurrent DCM makers/checkers**, ~180–550 PDF pages per IPO, ~8 narrated IC Note sections per draft run (~1,500 input tokens + ~200 output tokens per section, up to 3 draft iterations per IPO).

### A. Monthly Infrastructure & API Cost Comparison (`ap-south-1`)

| Component | Tier 1: Hackathon / Pilot (App Runner + SQLite EBS/EFS or Render) | Tier 2: AU Bank Production (ECS Fargate 2x + RDS Postgres + S3 + ALB) | Notes & Sizing |
|---|---:|---:|---|
| **Compute** | **$15 – $25 / mo** (App Runner `1 vCPU / 2 GB` scale-to-idle; or Render Standard `$25/mo`) | **$58 – $74 / mo** (2 × ECS Fargate `1 vCPU / 2 GB` in `ap-south-1`, or **$22/mo** with 1 task + Fargate Spot for OCR workers) | Handles 554-page PDFs (~300 MB RSS peak) with >6x memory headroom |
| **Database** | **$0 / mo** (SQLite WAL on attached volume) | **$14 – $29 / mo** (RDS PostgreSQL `db.t4g.micro` Single-AZ `$14/mo`; Multi-AZ `$28/mo` for HA) | Stores session metadata, overlays, comments, and SHA-256 audit events (<5 GB) |
| **Object Storage (S3)** | **$1 / mo** | **$2 – $4 / mo** (S3 Standard + Glacier Instant Retrieval after 90 days; ~50 GB filings + deliverables) | Encrypted SSE-KMS; Object Lock for 7-year SEBI/RBI audit retention |
| **Networking & Secrets** | **$0 – $2 / mo** (included in App Runner) | **$20 – $24 / mo** (ALB `$18/mo` + Secrets Manager `$0.80/mo` for 2 secrets + S3 VPC Gateway Endpoint `$0`) | Private subnets; no NAT Gateway charge when using VPC endpoints |
| **LLM API (`gpt-4o-mini`)** | **$0 / mo** (`offline_stub` default) or **~$0.08 / mo** | **~$0.10 – $0.25 / mo** (`gpt-4o-mini` @ $0.15/1M in, $0.60/1M out for 10 IPOs × 3 runs) | Even with `gpt-4o` ($2.50/$10 per 1M), 10 IPOs/mo costs **<$3.50/mo** |
| **Total Monthly Cost** | **$16 – $28 / mo** (~₹1,350 – ₹2,350/mo) | **$94 – $131 / mo** (~₹7,900 – ₹11,000/mo) | **<$135/month** full enterprise HA stack |

### B. Per-IPO Unit Economics & Cost-Optimisation Levers

- **Per-IPO Marginal Compute + LLM Cost (at 10 IPOs/month):**
  - Pilot Tier: **~$2.00 / IPO** (~₹170 / IPO)
  - Enterprise HA Tier: **~$10.50 / IPO** (~₹880 / IPO), of which LLM API calls are **<$0.03 / IPO** (`gpt-4o-mini`).
  - Compared against ~6–10 hours of manual analyst + checker effort per IPO (~₹15,000–₹25,000 loaded cost), FolioProof delivers **>95% unit-cost reduction per IPO** while enforcing 100% verbatim citation and SHA-256 audit integrity.

#### 5 Built-In Cost Optimisation Levers
1. **Deterministic Extraction + Decimal Engine First (`$0` LLM tokens):** 100% of numbers, tables, 8-domain field extraction, financial ratios, and policy checks execute locally via PyMuPDF/pdfplumber/Tesseract + Python `Decimal` — saving >90% of token spend vs. naive "send full 554-page PDF to LLM" architectures.
2. **SHA-256 Parse Caching (`VERIDEAL_PARSE_CACHE_DIR`):** A 554-page RHP is parsed & OCR'd **once** (`58.1 s` -> `0.01 s` cached), eliminating repeated CPU/Fargate compute on re-runs and checker reviews.
3. **Section-Scoped Context (`<facts>` JSON):** Only the active IC Note section's cited facts (~1.5k tokens, not the 554-page prospectus) are sent to ChatGPT API, capping LLM cost at **<₹2.50 per IPO** on `gpt-4o-mini`.
4. **Fargate Scale-to-Zero / Scheduled Business-Hours Scaling:** Scaling ECS tasks to 0 outside IST market hours (e.g., 21:00–08:00 IST + weekends) cuts Fargate compute cost by **~55%** (**~$32/mo** instead of ~$70/mo).
5. **S3 Lifecycle + VPC Gateway Endpoints:** Auto-tier archived IPO packages to S3 Glacier Instant Retrieval after 90 days (68% storage savings) and route S3 traffic over free VPC Gateway Endpoints instead of NAT Gateways.

---

## 5. Deployment Commands

### A. Local Docker Compose (with `/health` + SQLite WAL)
```bash
docker compose up --build -d
curl -s http://localhost:8000/health | python3 -m json.tool
# Optional local PostgreSQL test profile:
# DATABASE_URL=postgresql://folioproof:folioproof_local@postgres:5432/folioproof docker compose --profile postgres up -d
```

### B. Live Cloud Deploy (Render / Google Cloud Run)
- **Render (One-Click Blueprint):** Push repo containing `render.yaml` + `Dockerfile` and create a Blueprint service on Render; health check automatically probes `/health` and starts in `<10s` with `offline_stub` fallback.
- **Google Cloud Run:**
  ```bash
  gcloud builds submit --tag REGION-docker.pkg.dev/PROJECT_ID/folioproof/folioproof:latest
  gcloud run services replace deploy/cloudrun.yaml --region asia-south1
  ```

### C. AWS ECS Fargate / App Runner Quick Deploy (`ap-south-1`)
```bash
# 1. Build & push container to Amazon ECR
aws ecr create-repository --repository-name folioproof --region ap-south-1
aws ecr get-login-password --region ap-south-1 | docker login --username AWS --password-stdin ACCOUNT_ID.dkr.ecr.ap-south-1.amazonaws.com
docker build --platform linux/amd64 -t folioproof:latest .
docker tag folioproof:latest ACCOUNT_ID.dkr.ecr.ap-south-1.amazonaws.com/folioproof:latest
docker push ACCOUNT_ID.dkr.ecr.ap-south-1.amazonaws.com/folioproof:latest

# 2. Production environment variables (ECS Task Definition / App Runner)
# VERIDEAL_ALLOW_DEMO_ROLE_SWITCH=0
# DATABASE_URL=postgresql://folioproof:<secret>@<rds-endpoint>:5432/folioproof
# VERIDEAL_LLM_PROVIDER=openai_compatible
# VERIDEAL_LLM_BASE_URL=https://api.openai.com/v1
# VERIDEAL_LLM_MODEL=gpt-4o-mini
# VERIDEAL_LLM_API_KEY=<from AWS Secrets Manager>
# VERIDEAL_LLM_FALLBACK=offline_stub
```
