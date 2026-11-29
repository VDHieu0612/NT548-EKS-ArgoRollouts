locals {
  stack  = "nt548-rollouts-lab"
  branch = "feat/eks-argo-rollouts-cicd"
  tags = {
    Project          = "nt548"
    Environment      = "feature-lab"
    DeploymentBranch = local.branch
    IsolationScope   = local.stack
    ManagedBy        = "Terraform"
  }
}

module "vpc" {
  source               = "../../../modules/vpc"
  project_name         = "nt548-rollouts"
  environment          = "lab"
  vpc_cidr             = "10.48.0.0/16"
  availability_zones   = ["us-east-1a", "us-east-1b"]
  public_subnet_cidrs  = ["10.48.1.0/24", "10.48.2.0/24"]
  private_subnet_cidrs = ["10.48.10.0/24", "10.48.20.0/24"]
  enable_nat_gateway   = true
  single_nat_gateway   = true
  tags                 = local.tags
}

module "ecr" {
  source               = "../../../modules/ecr"
  project_name         = local.stack
  environment          = "feature-lab"
  repository_names     = ["backend", "frontend"]
  image_tag_mutability = "IMMUTABLE"
  expire_tagged_images = false
  tags                 = local.tags
}

module "eks" {
  source                              = "../../../modules/eks"
  project_name                        = "nt548-rollouts"
  environment                         = "lab"
  kubernetes_version                  = "1.34"
  vpc_id                              = module.vpc.vpc_id
  subnet_ids                          = module.vpc.private_subnet_ids
  node_instance_types                 = var.node_instance_types
  node_ami_type                       = "AL2023_x86_64_STANDARD"
  node_desired_size                   = 2
  node_min_size                       = 0
  node_max_size                       = 3
  authentication_mode                 = "API_AND_CONFIG_MAP"
  bootstrap_creator_admin_permissions = false
  public_access_cidrs                 = var.public_access_cidrs
  access_principals = {
    provisioner = {
      principal_arn     = var.provisioner_principal_arn
      kubernetes_groups = []
      administrator     = true
    }
    ci = {
      principal_arn     = local.ci_principal_arn
      kubernetes_groups = ["nt548-deployer"]
      administrator     = false
    }
  }
  tags = local.tags
}
