output "repository_urls" {
  description = "Danh sách URLs của các ECR repositories"
  value       = aws_ecr_repository.main[*].repository_url
}

output "repository_arns" {
  description = "Danh sách ARNs của các ECR repositories"
  value       = aws_ecr_repository.main[*].arn
}
