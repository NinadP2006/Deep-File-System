output "bucket_name" {
  value = aws_s3_bucket.files.id
}

output "bucket_arn" {
  value = aws_s3_bucket.files.arn
}

output "table_name" {
  value = aws_dynamodb_table.files.name
}

output "table_arn" {
  value = aws_dynamodb_table.files.arn
}

output "delete_queue_url" {
  value = aws_sqs_queue.delete.url
}

output "delete_queue_arn" {
  value = aws_sqs_queue.delete.arn
}
