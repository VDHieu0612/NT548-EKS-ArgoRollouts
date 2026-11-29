locals {
  ci_principal_arn = var.ci_principal_arn == null ? aws_iam_role.ci[0].arn : var.ci_principal_arn
  attach_ci        = var.ci_principal_arn == null || var.attach_existing_ci_policies
  ci_is_user       = var.ci_principal_arn == null ? false : can(regex(":user/", var.ci_principal_arn))
  ci_name          = element(reverse(split("/", local.ci_principal_arn)), 0)
}

resource "aws_iam_role" "ci" {
  count = var.ci_principal_arn == null ? 1 : 0
  name  = "${local.stack}-actions"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { AWS = var.provisioner_principal_arn }
    }]
  })
  tags = local.tags
}

resource "aws_iam_policy" "ci" {
  for_each = { publisher = "iam-publisher.example.json", deployer = "iam-deployer.example.json" }
  name     = "${local.stack}-${each.key}"
  policy = replace(replace(replace(
    file("${path.module}/../../../../k8s-manifests/access/${each.value}"),
    "ACCOUNT_ID", var.aws_account_id), "CLUSTER_NAME", "${local.stack}-cluster"),
  ":repository/nt548/", ":repository/${local.stack}/")
  tags = local.tags
  lifecycle {
    precondition {
      condition = startswith(var.provisioner_principal_arn, "arn:aws:iam::${var.aws_account_id}:") && (
        var.ci_principal_arn == null ? true : (
          startswith(var.ci_principal_arn, "arn:aws:iam::${var.aws_account_id}:") && var.ci_principal_arn != var.provisioner_principal_arn
        )
      )
      error_message = "Provisioner and CI must be distinct IAM principals in the explicitly selected test account."
    }
  }
}

resource "aws_iam_role_policy_attachment" "ci" {
  for_each   = local.attach_ci && !local.ci_is_user ? aws_iam_policy.ci : {}
  role       = local.ci_name
  policy_arn = each.value.arn
}

resource "aws_iam_user_policy_attachment" "ci" {
  for_each   = local.attach_ci && local.ci_is_user ? aws_iam_policy.ci : {}
  user       = local.ci_name
  policy_arn = each.value.arn
}
