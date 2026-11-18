output "vpc_id" {
  description = "ID của VPC"
  value       = module.vpc.vpc_id
}

output "public_subnet_ids" {
  description = "Danh sách ID các Public Subnets"
  value       = module.vpc.public_subnet_ids
}

output "private_subnet_ids" {
  description = "Danh sách ID các Private Subnets"
  value       = module.vpc.private_subnet_ids
}

output "nat_gateway_ids" {
  description = "Danh sách ID của NAT Gateway"
  value       = module.vpc.nat_gateway_ids
}

output "ecr_repository_urls" {
  description = "Danh sách URL kho chứa Amazon ECR"
  value       = module.ecr.repository_urls
}

output "eks_cluster_name" {
  description = "Tên cụm EKS"
  value       = module.eks.cluster_name
}

output "eks_cluster_endpoint" {
  description = "Endpoint kết nối API của cụm EKS"
  value       = module.eks.cluster_endpoint
}

output "kubeconfig_command" {
  description = "Lệnh cấu hình kubectl để kết nối vào EKS cluster"
  value       = "aws eks update-kubeconfig --name ${module.eks.cluster_name} --region ${var.aws_region}"
}
