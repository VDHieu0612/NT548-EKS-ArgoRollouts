locals {
  github_oidc_provider_arn = var.existing_github_oidc_provider_arn == null ? aws_iam_openid_connect_provider.github[0].arn : var.existing_github_oidc_provider_arn
  # Keep the plain repository name separate from the immutable OIDC repo segment.
  github_oidc_repository = "${replace(var.github_repository, "/", "@${var.github_repository_owner_id}/")}@${var.github_repository_id}"
  ci_environments        = { publisher = "dev-publish", deployer = "dev-deploy" }
}

# Account-wide provider: reuse explicitly without taking ownership automatically.
resource "aws_iam_openid_connect_provider" "github" {
  count          = var.existing_github_oidc_provider_arn == null ? 1 : 0
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
  tags           = local.tags
}

resource "aws_iam_role" "ci" {
  for_each             = local.ci_environments
  name                 = "${local.stack}-${each.key}"
  max_session_duration = 3600
  permissions_boundary = aws_iam_policy.ci[each.key].arn
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = local.github_oidc_provider_arn }
      Condition = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub" = "repo:${local.github_oidc_repository}:environment:${each.value}"
        }
      }
    }]
  })
  tags = local.tags
  lifecycle {
    precondition {
      condition     = terraform.workspace == "default"
      error_message = "Use the default workspace: Add-ons reads the fixed shared dev Core state."
    }
    precondition {
      condition     = startswith(var.provisioner_principal_arn, "arn:aws:iam::${var.aws_account_id}:") && !contains(["arn:aws:iam::${var.aws_account_id}:role/${local.stack}-publisher", "arn:aws:iam::${var.aws_account_id}:role/${local.stack}-deployer"], var.provisioner_principal_arn)
      error_message = "Provisioner must belong to the selected account and differ from both CI roles."
    }
    precondition {
      condition     = var.existing_github_oidc_provider_arn == null ? true : var.existing_github_oidc_provider_arn == "arn:aws:iam::${var.aws_account_id}:oidc-provider/token.actions.githubusercontent.com"
      error_message = "Existing GitHub OIDC provider must belong to the selected account."
    }
  }
}

resource "aws_iam_policy" "ci" {
  for_each = local.ci_environments
  name     = "${local.stack}-${each.key}"
  policy = replace(replace(
    file("${path.module}/../../../../k8s-manifests/access/iam-${each.key}.example.json"),
  "ACCOUNT_ID", var.aws_account_id), "CLUSTER_NAME", "${local.stack}-cluster")
  tags = local.tags
}

resource "aws_iam_role_policy_attachment" "ci" {
  for_each   = local.ci_environments
  role       = aws_iam_role.ci[each.key].name
  policy_arn = aws_iam_policy.ci[each.key].arn
}
