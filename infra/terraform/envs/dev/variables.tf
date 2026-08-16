variable "region" {
  type    = string
  default = "us-east-1"
}

variable "environment" {
  type    = string
  default = "dev"
}

variable "bucket_name" {
  type        = string
  description = "Globally unique bucket name, e.g. acme-dfs-dev-files"
}

variable "image_uri" {
  type        = string
  description = "Container image URI (push to the ECR repo this stack creates)"
}

variable "certificate_arn" {
  type    = string
  default = null
}

variable "allowed_origins" {
  type    = list(string)
  default = ["*"]
}

variable "alarm_topic_arns" {
  type    = list(string)
  default = []
}
