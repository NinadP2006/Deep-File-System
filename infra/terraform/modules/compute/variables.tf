variable "name_prefix" {
  type = string
}

variable "region" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "public_subnet_ids" {
  type = list(string)
}

variable "private_subnet_ids" {
  type = list(string)
}

variable "alb_security_group_id" {
  type = string
}

variable "app_security_group_id" {
  type = string
}

variable "image_uri" {
  type        = string
  description = "Container image for the API and delete worker"
}

variable "app_port" {
  type    = number
  default = 8000
}

variable "task_cpu" {
  type    = number
  default = 512
}

variable "task_memory" {
  type    = number
  default = 1024
}

variable "min_capacity" {
  type        = number
  default     = 2
  description = "Minimum running tasks; must be >= 2 (FR-15)"

  validation {
    condition     = var.min_capacity >= 2
    error_message = "At least two application instances are required."
  }
}

variable "max_capacity" {
  type    = number
  default = 10
}

variable "certificate_arn" {
  type        = string
  default     = null
  description = "ACM certificate for the HTTPS listener; HTTP-only when null (dev)"
}

variable "bucket_name" {
  type = string
}

variable "bucket_arn" {
  type = string
}

variable "table_name" {
  type = string
}

variable "table_arn" {
  type = string
}

variable "delete_queue_url" {
  type = string
}

variable "delete_queue_arn" {
  type = string
}

variable "delete_dlq_name" {
  type = string
}

variable "presigned_url_ttl_seconds" {
  type    = number
  default = 900
}

variable "alarm_topic_arns" {
  type    = list(string)
  default = []
}

variable "error_alarm_threshold" {
  type    = number
  default = 5
}

variable "enable_deletion_protection" {
  type    = bool
  default = false
}
