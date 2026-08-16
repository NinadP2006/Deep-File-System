variable "name_prefix" {
  type        = string
  description = "Prefix applied to queue names"
}

variable "bucket_name" {
  type        = string
  description = "Globally unique S3 bucket name for file bytes"
}

variable "table_name" {
  type        = string
  description = "DynamoDB table holding file metadata"
}

variable "kms_key_arn" {
  type        = string
  default     = null
  description = "Customer-managed KMS key. Falls back to SSE-S3 / AWS-owned keys when null."
}

variable "allowed_origins" {
  type        = list(string)
  default     = ["*"]
  description = "Origins allowed to PUT/GET presigned URLs from a browser"
}

variable "noncurrent_version_retention_days" {
  type        = number
  default     = 30
  description = "How long superseded object versions are retained"
}
