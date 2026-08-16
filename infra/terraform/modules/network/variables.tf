variable "name_prefix" {
  type = string
}

variable "region" {
  type = string
}

variable "vpc_cidr" {
  type    = string
  default = "10.20.0.0/16"
}

variable "az_count" {
  type        = number
  default     = 2
  description = "Number of AZs; must be >= 2 (FR-15)"

  validation {
    condition     = var.az_count >= 2
    error_message = "At least two Availability Zones are required."
  }
}

variable "app_port" {
  type    = number
  default = 8000
}
