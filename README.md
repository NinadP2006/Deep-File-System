# Distributed File Storage System (S3 + DynamoDB)

Stateless REST API for file storage. **File bytes never touch an application server**: clients
PUT/GET directly against S3 using short-lived presigned URLs, and the API only manages metadata
in DynamoDB. Any app instance can serve any request, so instances are disposable.

Implements v1.0 of the design doc; see [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md)
for how each requirement maps to code and infrastructure.

## Layout

```
app/                  FastAPI service + async delete worker
  routes.py           HTTP surface
  service.py          business rules (ownership, state machine, presign orchestration)
  repository.py       DynamoDB access; every mutation is a conditional write
  storage.py          S3 presigning, multipart, versioned deletes
  worker.py           SQS consumer performing the hard delete
infra/terraform/      storage / network / compute modules + a dev environment
tests/                pytest + moto, exercising the real boto3 code paths
```

## API

| Method | Path | Notes |
| --- | --- | --- |
| `POST` | `/files/upload-url` | Creates an `UPLOADING` record, returns a presigned PUT (or per-part URLs above 100 MB) |
| `POST` | `/files/{id}/complete` | Verifies the object in S3, completes multipart, flips to `ACTIVE` |
| `GET` | `/files/{id}` | Metadata + presigned download URL |
| `GET` | `/files?cursor=&limit=` | Owner's files, newest first, cursor-paginated |
| `PATCH` | `/files/{id}` | Rename / tags / description; the S3 object is untouched |
| `DELETE` | `/files/{id}` | Soft-delete now, S3 cleanup via SQS |
| `GET` | `/health` | ALB health check |

All endpoints except `/health` require `Authorization: Bearer <JWT>`; the `sub` claim is the owner
id. Errors are `{"error": {"code": ..., "message": ...}}` with stable codes
(`unauthorized`, `forbidden`, `file_not_found`, `invalid_request`, `invalid_state`,
`upload_incomplete`).

### Upload flow

```
POST /files/upload-url  -> { fileId, url }        # metadata written first
PUT  <url>              -> S3                     # bytes go straight to S3
POST /files/{id}/complete                          # HEAD + checksum -> ACTIVE
```

For files at or above `MULTIPART_THRESHOLD_BYTES` the response contains `parts[]` instead of
`url`; upload each part and pass the returned ETags to `/complete`.

## Local development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]" requests
pytest -q          # moto-backed, no AWS account needed
ruff check . && ruff format --check . && mypy
uvicorn app.main:app --reload   # needs real AWS credentials + env vars below
```

## Configuration

| Env var | Default | Purpose |
| --- | --- | --- |
| `AWS_REGION` | `us-east-1` | |
| `S3_BUCKET` | `dfs-files-dev` | Bucket for file bytes |
| `DYNAMODB_TABLE` | `Files` | Metadata table |
| `DYNAMODB_OWNER_INDEX` | `ownerId-createdAt-index` | GSI used for listing |
| `DELETE_QUEUE_URL` | _empty_ | SQS queue for hard deletes; deletes stay soft when unset |
| `PRESIGNED_URL_TTL_SECONDS` | `900` | Presigned URL lifetime |
| `MULTIPART_THRESHOLD_BYTES` | `104857600` | Size at which multipart kicks in |
| `JWT_SECRET` / `JWT_ALGORITHM` | dev secret / `HS256` | Token verification |

## Deploying

```bash
cd infra/terraform/envs/dev
terraform init
terraform apply -var bucket_name=<globally-unique> -var image_uri=<ecr-image>
```

Provisions: encrypted, versioned, private S3 bucket with TLS-only policy; DynamoDB table with the
`ownerId-createdAt-index` GSI and PITR; SQS delete queue + DLQ; a 2-AZ VPC with S3/DynamoDB
gateway endpoints; an ALB health-checking `/health` every 10s; an ECS Fargate service with a
minimum of two tasks, target-tracking autoscaling and a read-only root filesystem; a scoped task
IAM role; CloudWatch alarms for 5xx rate, p95 latency, unhealthy hosts, DynamoDB throttling and a
non-empty DLQ.

The ECR repository is created by the same stack, so the first apply needs a placeholder
`image_uri` (e.g. `public.ecr.aws/docker/library/python:3.11-slim`); push the real image and
re-apply.

## Not in v1

Cross-region DR, client-side encryption, file sharing between users, desktop sync, virus
scanning, and the delete undo window (the soft-delete record already stores `deletedAt`).
