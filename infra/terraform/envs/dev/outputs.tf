output "api_url" {
  value = "http://${module.compute.alb_dns_name}"
}

output "ecr_repository_url" {
  value = module.compute.ecr_repository_url
}

output "bucket_name" {
  value = module.storage.bucket_name
}

output "table_name" {
  value = module.storage.table_name
}

output "delete_queue_url" {
  value = module.storage.delete_queue_url
}
