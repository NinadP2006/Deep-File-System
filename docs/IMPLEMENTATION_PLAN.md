# Implementation Plan — Distributed File Storage System (S3 + DynamoDB)

Derived from the v1.0 design doc. Maps each milestone to concrete deliverables and
tracks what is in this repo today.

## Stack decisions

| Area | Choice | Rationale |
| --- | --- | --- |
| API | Python 3.10 + FastAPI + Pydantic v2 | Fast to build, typed request/response models, OpenAPI for free (FR-24 developer docs) |
| AWS SDK | boto3 | Presigned URLs, DynamoDB conditional writes, SQS |
| Auth | JWT bearer (HS256 dev secret / Cognito JWKS in prod) | FR-19, swappable verifier |
| Tests | pytest + moto | Runs the real boto3 code paths against mocked S3/DynamoDB/SQS, no AWS account needed in CI |
| Infra | Terraform | Modules for storage, network, compute |
| Compute | ECS Fargate behind an ALB across 2 AZs | Stateless, no local disk, autoscaled, satisfies FR-14 … FR-18 without managing EC2 AMIs |
| Async delete | SQS queue consumed by a worker | FR-11 |

## Phases

### M1 — Infra as code (this PR)
- `infra/terraform/modules/storage`: S3 bucket (versioning, SSE, public access block, CORS,
  lifecycle for aborted multipart uploads), DynamoDB `Files` table with
  `ownerId-createdAt-index` GSI, SQS delete queue + DLQ.
- `infra/terraform/modules/network`: VPC, 2 public + 2 private subnets across 2 AZs, NAT, SGs.
- `infra/terraform/modules/compute`: ALB (health check `/health`), ECS Fargate service
  (min 2 tasks, spread across AZs), task IAM role scoped to the bucket prefix/table/queue,
  target-tracking autoscaling, CloudWatch alarms (5xx rate, target latency, DynamoDB throttles).

### M2 — Core API (this PR)
Endpoints from §7 of the design doc, all owner-scoped:

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/files/upload-url` | Creates `UPLOADING` record first (FR-2), then returns presigned PUT or multipart upload id |
| POST | `/files/{id}/complete` | HEAD the object, validate size/checksum, flip to `ACTIVE` (FR-4) |
| GET | `/files/{id}` | Metadata + short-lived presigned GET (FR-6, FR-7) |
| GET | `/files?cursor=&limit=` | GSI query, opaque cursor pagination (FR-8, FR-9) |
| PATCH | `/files/{id}` | Rename / tags / description, S3 object untouched (FR-10) |
| DELETE | `/files/{id}` | Conditional update to `DELETED` + SQS message (FR-11, FR-12) |
| GET | `/health` | Liveness for the ALB (FR-16) |

Key invariants:
- Bytes never traverse the API. Every transfer is a presigned S3 URL (FR-1, FR-6).
- Every DynamoDB mutation is a conditional update on `ownerId` and current `status`, so two
  concurrent servers cannot corrupt state — this is what makes the tier disposable (FR-14).
- `status != ACTIVE` is invisible to list/get/download (FR-12).

### M3 — Multipart
Files above `MULTIPART_THRESHOLD_BYTES` (default 100 MB) get `CreateMultipartUpload` plus one
presigned `UploadPart` URL per part; `/complete` calls `CompleteMultipartUpload` with the
client-supplied ETags (FR-3, 5 TB max object).

### M4 — Deploy
`terraform apply` per environment, image pushed to ECR, service rolls out across 2+ AZs.

### M5 — Failure test
Stop one Fargate task / drain one AZ, assert continued 2xx and no metadata loss.

### M6 — Async cleanup + CDN
Delete worker (`app/worker.py`) drains the SQS queue and removes all object versions.
CloudFront signed URLs as a download fast path.

### M7 — Hardening
Cognito JWKS verification, load test, budget alarms, security review.

## Deferred (matches §1.4 / §12)
Cross-region DR, client-side encryption, sharing/permissions, desktop sync, virus scanning,
retention/undo window (v1.1 — the soft-delete record already carries `deletedAt`, so the undo
window is an additive change).

## Open questions carried from the doc
1. Retention window default before hard delete (proposal: 7 days, worker skips messages younger
   than the window).
2. Checksum algorithm enforcement: v1 stores a client-provided SHA-256 and cross-checks S3's
   `ChecksumSHA256` when present; making it mandatory requires clients to send the header on PUT.
3. Cognito user pool vs. self-issued JWTs — the verifier is behind one interface either way.
