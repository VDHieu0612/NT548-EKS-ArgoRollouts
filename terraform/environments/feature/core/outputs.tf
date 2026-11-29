output "deployment_config" {
  value = {
    AWS_ACCOUNT_ID   = var.aws_account_id
    AWS_REGION       = "us-east-1"
    DEPLOY_BRANCH    = local.branch
    EKS_CLUSTER_NAME = module.eks.cluster_name
    ECR_PREFIX       = local.stack
    ECR_BACKEND_URI  = "${var.aws_account_id}.dkr.ecr.us-east-1.amazonaws.com/${local.stack}/backend"
    ECR_FRONTEND_URI = "${var.aws_account_id}.dkr.ecr.us-east-1.amazonaws.com/${local.stack}/frontend"
  }
}
output "cluster_name" { value = module.eks.cluster_name }
output "cluster_endpoint" { value = module.eks.cluster_endpoint }
output "cluster_ca" { value = module.eks.cluster_certificate_authority_data }
output "account_id" { value = var.aws_account_id }
output "ci_principal_arn" { value = local.ci_principal_arn }
output "ci_policy_arns" { value = { for name, policy in aws_iam_policy.ci : name => policy.arn } }
