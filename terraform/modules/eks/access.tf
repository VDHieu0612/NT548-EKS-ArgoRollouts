# Empty by default: existing dev ownership/authentication is unchanged.
resource "aws_eks_access_entry" "principals" {
  for_each          = var.access_principals
  cluster_name      = aws_eks_cluster.main.name
  principal_arn     = each.value.principal_arn
  kubernetes_groups = each.value.kubernetes_groups
  type              = "STANDARD"
  tags              = var.tags

  lifecycle {
    precondition {
      condition     = contains(["API", "API_AND_CONFIG_MAP"], var.authentication_mode)
      error_message = "Access entries require API or API_AND_CONFIG_MAP authentication."
    }
  }
}

# Provisioner only: CI receives its namespaced Kubernetes group/RBAC instead.
resource "aws_eks_access_policy_association" "administrators" {
  for_each      = { for name, principal in var.access_principals : name => principal if principal.administrator }
  cluster_name  = aws_eks_cluster.main.name
  principal_arn = aws_eks_access_entry.principals[each.key].principal_arn
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"
  access_scope {
    type = "cluster"
  }
}
