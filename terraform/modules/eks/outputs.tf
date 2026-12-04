output "cluster_name" {
  description = "Tên cụm EKS"
  value       = aws_eks_cluster.main.name
}

output "cluster_endpoint" {
  description = "Endpoint API của cụm EKS"
  value       = aws_eks_cluster.main.endpoint
}

output "cluster_arn" {
  description = "ARN của cụm EKS"
  value       = aws_eks_cluster.main.arn
}

output "cluster_certificate_authority_data" {
  description = "Chứng chỉ CA của cụm EKS"
  value       = aws_eks_cluster.main.certificate_authority[0].data
}

output "node_group_arn" {
  description = "ARN của Node Group"
  value       = aws_eks_node_group.main.arn
}

output "access_entry_groups" {
  description = "Review the Kubernetes groups granted through explicit EKS access entries."
  value       = { for name, entry in aws_eks_access_entry.principals : name => entry.kubernetes_groups }
}

output "administrator_principals" {
  description = "Only principals with an associated EKS cluster-admin access policy."
  value       = keys(aws_eks_access_policy_association.administrators)
}
