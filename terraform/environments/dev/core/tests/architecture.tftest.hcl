mock_provider "aws" {
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/mock-runtime" }
  }
  mock_resource "aws_iam_policy" {
    defaults = { arn = "arn:aws:iam::123456789012:policy/mock-policy" }
  }
}

override_resource {
  target = aws_iam_role.ci["deployer"]
  values = { arn = "arn:aws:iam::123456789012:role/nt548-dev-deployer" }
}
override_resource {
  target = aws_iam_role.ci["publisher"]
  values = { arn = "arn:aws:iam::123456789012:role/nt548-dev-publisher" }
}

# Plan-time policy ARNs require Terraform >= 1.11; CI pins 1.17.1.
override_resource {
  target          = aws_iam_policy.ci["publisher"]
  override_during = plan
  values          = { arn = "arn:aws:iam::123456789012:policy/nt548-dev-publisher" }
}

override_resource {
  target          = aws_iam_policy.ci["deployer"]
  override_during = plan
  values          = { arn = "arn:aws:iam::123456789012:policy/nt548-dev-deployer" }
}

variables {
  aws_account_id                    = "123456789012"
  provisioner_principal_arn         = "arn:aws:iam::123456789012:user/nt548-provisioner"
  public_access_cidrs               = ["203.0.113.10/32"]
  existing_github_oidc_provider_arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com"
}

run "shared_dev_architecture" {
  command = plan
  assert {
    condition     = module.vpc.vpc_cidr_block == "10.0.0.0/16" && module.eks.cluster_name == "nt548-dev-cluster"
    error_message = "Shared dev VPC and cluster identity must remain stable."
  }
  assert {
    condition     = length(aws_iam_openid_connect_provider.github) == 0
    error_message = "An existing OIDC provider must remain outside this state."
  }
  assert {
    condition     = aws_iam_role.ci["publisher"].name != aws_iam_role.ci["deployer"].name && length(aws_iam_role_policy_attachment.ci) == 2
    error_message = "Publisher and deployer must use separate roles and attachments."
  }
  assert {
    condition     = jsondecode(aws_iam_role.ci["publisher"].assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"] == "repo:VDHieu0612@181483534/NT548-EKS-ArgoRollouts@1460299634:environment:dev-publish" && jsondecode(aws_iam_role.ci["deployer"].assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"] == "repo:VDHieu0612@181483534/NT548-EKS-ArgoRollouts@1460299634:environment:dev-deploy"
    error_message = "Trust must match the CloudTrail immutable subject for each exact Environment."
  }
  assert {
    condition = alltrue([for role, environment in { publisher = "dev-publish", deployer = "dev-deploy" } : jsondecode(aws_iam_role.ci[role].assume_role_policy) == {
      Version = "2012-10-17"
      Statement = [{
        Effect    = "Allow"
        Action    = "sts:AssumeRoleWithWebIdentity"
        Principal = { Federated = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com" }
        Condition = {
          StringEquals = {
            "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
            "token.actions.githubusercontent.com:sub" = "repo:VDHieu0612@181483534/NT548-EKS-ArgoRollouts@1460299634:environment:${environment}"
          }
        }
      }]
    }])
    error_message = "Both complete trust policies must retain one exact GitHub principal, action, audience and Environment; no extra grants."
  }
  assert {
    condition     = alltrue([for role in ["publisher", "deployer"] : aws_iam_role.ci[role].name == "nt548-dev-${role}" && aws_iam_role.ci[role].max_session_duration == 3600 && aws_iam_role.ci[role].permissions_boundary == aws_iam_policy.ci[role].arn && aws_iam_role_policy_attachment.ci[role].policy_arn == aws_iam_policy.ci[role].arn]) && output.github_repository == "VDHieu0612/NT548-EKS-ArgoRollouts"
    error_message = "Preserve role names, session limits, per-role boundaries/attachments and the plain GitHub repository output."
  }
  assert {
    condition     = toset(jsondecode(aws_iam_policy.ci["publisher"].policy).Statement[1].Resource) == toset(["arn:aws:ecr:us-east-1:123456789012:repository/nt548/backend", "arn:aws:ecr:us-east-1:123456789012:repository/nt548/frontend"])
    error_message = "ECR grants must cover only the two shared repositories."
  }
  assert {
    condition     = toset(keys(module.eks.access_entry_groups)) == toset(["provisioner", "deployer"]) && toset(module.eks.access_entry_groups["deployer"]) == toset(["nt548-deployer"]) && module.eks.administrator_principals == ["provisioner"]
    error_message = "Only provisioner may have cluster-admin; publisher must have no EKS entry."
  }
}

run "wrong_provisioner_account" {
  command = plan
  variables { provisioner_principal_arn = "arn:aws:iam::999999999999:user/admin" }
  expect_failures = [aws_iam_role.ci]
}

run "create_new_oidc_provider" {
  command = plan
  variables { existing_github_oidc_provider_arn = null }
  assert {
    condition     = length(aws_iam_openid_connect_provider.github) == 1 && aws_iam_openid_connect_provider.github[0].url == "https://token.actions.githubusercontent.com" && toset(aws_iam_openid_connect_provider.github[0].client_id_list) == toset(["sts.amazonaws.com"])
    error_message = "A new account must create exactly the GitHub provider with the STS audience."
  }
}

run "wrong_oidc_account" {
  command = plan
  variables { existing_github_oidc_provider_arn = "arn:aws:iam::999999999999:oidc-provider/token.actions.githubusercontent.com" }
  expect_failures = [aws_iam_role.ci]
}

run "invalid_api_cidr" {
  command = plan
  variables { public_access_cidrs = ["invalid"] }
  expect_failures = [var.public_access_cidrs]
}

run "wildcard_repository" {
  command = plan
  variables { github_repository = "VDHieu0612/*" }
  expect_failures = [var.github_repository]
}

run "immutable_repository_inputs" {
  command = plan
  variables {
    github_repository          = "another-owner/another-repo"
    github_repository_owner_id = "12345"
    github_repository_id       = "67890"
  }
  assert {
    condition     = alltrue([for role, environment in { publisher = "dev-publish", deployer = "dev-deploy" } : jsondecode(aws_iam_role.ci[role].assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"] == "repo:another-owner@12345/another-repo@67890:environment:${environment}"])
    error_message = "Both subjects must use the supplied names and immutable IDs, with fixed role Environments."
  }
}

run "ids_must_not_be_embedded_in_repository_name" {
  command = plan
  variables { github_repository = "VDHieu0612@181483534/NT548-EKS-ArgoRollouts@1460299634" }
  expect_failures = [var.github_repository]
}

run "wildcard_owner_id" {
  command = plan
  variables { github_repository_owner_id = "*" }
  expect_failures = [var.github_repository_owner_id]
}

run "wildcard_repository_id" {
  command = plan
  variables { github_repository_id = "*" }
  expect_failures = [var.github_repository_id]
}

run "empty_owner_id" {
  command = plan
  variables { github_repository_owner_id = "" }
  expect_failures = [var.github_repository_owner_id]
}

run "empty_repository_id" {
  command = plan
  variables { github_repository_id = "" }
  expect_failures = [var.github_repository_id]
}

run "nonnumeric_owner_id" {
  command = plan
  variables { github_repository_owner_id = "181483534:environment:other" }
  expect_failures = [var.github_repository_owner_id]
}

run "nonnumeric_repository_id" {
  command = plan
  variables { github_repository_id = "1460299634:ref:refs/heads/main" }
  expect_failures = [var.github_repository_id]
}

run "zero_owner_id" {
  command = plan
  variables { github_repository_owner_id = "0" }
  expect_failures = [var.github_repository_owner_id]
}

run "zero_repository_id" {
  command = plan
  variables { github_repository_id = "0" }
  expect_failures = [var.github_repository_id]
}

run "ecr_retention_and_names" {
  command = plan
  module { source = "../../../modules/ecr" }
  variables {
    project_name         = "nt548"
    environment          = "dev"
    repository_names     = ["frontend", "backend"]
    image_tag_mutability = "IMMUTABLE"
    expire_tagged_images = false
  }
  assert {
    condition     = toset(aws_ecr_repository.main[*].name) == toset(["nt548/backend", "nt548/frontend"]) && alltrue([for repo in aws_ecr_repository.main : repo.image_tag_mutability == "IMMUTABLE" && repo.image_scanning_configuration[0].scan_on_push])
    error_message = "Only shared ECR names with immutable, scanned images are allowed."
  }
  assert {
    condition     = alltrue([for policy in aws_ecr_lifecycle_policy.main : jsondecode(policy.policy).rules[0].selection.tagStatus == "untagged" && jsondecode(policy.policy).rules[0].selection.countNumber == 7])
    error_message = "Retain all tagged SHA images for rollback."
  }
}

run "vpc_subnets_and_single_nat" {
  command = plan
  module { source = "../../../modules/vpc" }
  assert {
    condition     = aws_vpc.main.cidr_block == "10.0.0.0/16" && toset(aws_subnet.public[*].cidr_block) == toset(["10.0.1.0/24", "10.0.2.0/24"]) && toset(aws_subnet.private[*].cidr_block) == toset(["10.0.10.0/24", "10.0.20.0/24"])
    error_message = "Dev subnets must remain inside the agreed VPC without overlap."
  }
  assert {
    condition     = length(aws_nat_gateway.main) == 1 && length(aws_route_table.private) == 1 && length(aws_route_table_association.private) == 2
    error_message = "Both private subnets must use the shared single NAT route table."
  }
}

run "vpc_multi_nat" {
  command = plan
  module { source = "../../../modules/vpc" }
  variables { single_nat_gateway = false }
  assert {
    condition     = length(aws_nat_gateway.main) == 2 && length(aws_route_table.private) == 2 && length(aws_route_table_association.private) == 2
    error_message = "Preserve multi-NAT route associations."
  }
}

run "vpc_without_nat" {
  command = plan
  module { source = "../../../modules/vpc" }
  variables { enable_nat_gateway = false }
  assert {
    condition     = length(aws_nat_gateway.main) == 0 && length(aws_route_table.private) == 0 && length(aws_route_table_association.private) == 0
    error_message = "Disabling NAT must not leave invalid route associations."
  }
}
