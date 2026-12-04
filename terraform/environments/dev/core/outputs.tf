output "deployment_config" {
  description = "Nonsecret repository variables shared by publisher, writer and deployer."
  value = {
    AWS_ACCOUNT_ID   = var.aws_account_id
    EKS_CLUSTER_NAME = module.eks.cluster_name
    ECR_BACKEND_URI  = module.ecr.repository_urls[1]
    ECR_FRONTEND_URI = module.ecr.repository_urls[0]
  }
}
output "publisher_role_arn" { value = aws_iam_role.ci["publisher"].arn }
output "deployer_role_arn" { value = aws_iam_role.ci["deployer"].arn }
output "github_oidc_provider_arn" { value = local.github_oidc_provider_arn }
output "github_repository" { value = var.github_repository }
output "cluster_name" { value = module.eks.cluster_name }
output "cluster_endpoint" { value = module.eks.cluster_endpoint }
output "cluster_ca" { value = module.eks.cluster_certificate_authority_data }
output "account_id" { value = var.aws_account_id }
output "ci_policy_arns" { value = { for name, policy in aws_iam_policy.ci : name => policy.arn } }
output "vpc_id" { value = module.vpc.vpc_id }
output "public_subnet_ids" { value = module.vpc.public_subnet_ids }
output "private_subnet_ids" { value = module.vpc.private_subnet_ids }
output "nat_gateway_ids" { value = module.vpc.nat_gateway_ids }
output "ecr_repository_urls" { value = module.ecr.repository_urls }
output "kubeconfig_command" { value = "aws eks update-kubeconfig --name ${module.eks.cluster_name} --region us-east-1" }
