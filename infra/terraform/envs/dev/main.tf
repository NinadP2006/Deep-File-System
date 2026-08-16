terraform {
  required_version = ">= 1.5"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.40"
    }
  }

  # Configure remote state per environment, e.g.
  # backend "s3" { bucket = "..." key = "dfs/dev.tfstate" region = "us-east-1" dynamodb_table = "..." }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project     = "distributed-file-storage"
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}

locals {
  name_prefix = "dfs-${var.environment}"
}

module "storage" {
  source = "../../modules/storage"

  name_prefix     = local.name_prefix
  bucket_name     = var.bucket_name
  table_name      = "${local.name_prefix}-files"
  allowed_origins = var.allowed_origins
}

module "network" {
  source = "../../modules/network"

  name_prefix = local.name_prefix
  region      = var.region
}

module "compute" {
  source = "../../modules/compute"

  name_prefix           = local.name_prefix
  region                = var.region
  vpc_id                = module.network.vpc_id
  public_subnet_ids     = module.network.public_subnet_ids
  private_subnet_ids    = module.network.private_subnet_ids
  alb_security_group_id = module.network.alb_security_group_id
  app_security_group_id = module.network.app_security_group_id

  image_uri       = var.image_uri
  certificate_arn = var.certificate_arn

  bucket_name      = module.storage.bucket_name
  bucket_arn       = module.storage.bucket_arn
  table_name       = module.storage.table_name
  table_arn        = module.storage.table_arn
  delete_queue_url = module.storage.delete_queue_url
  delete_queue_arn = module.storage.delete_queue_arn
  delete_dlq_name  = "${local.name_prefix}-file-delete-dlq"

  alarm_topic_arns = var.alarm_topic_arns
}
