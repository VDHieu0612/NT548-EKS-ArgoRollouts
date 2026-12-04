variable "aws_account_id" {
  description = "Expected account; must match the Core state before any add-on operation."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.aws_account_id))
    error_message = "Supply the shared AWS Personal account ID."
  }
}

# Standard Kubernetes resources only, so planning does not need custom Rollout CRDs.
resource "kubernetes_namespace_v1" "app" {
  metadata { name = "app" }
  lifecycle {
    precondition {
      condition     = terraform.workspace == "default" && data.terraform_remote_state.core.outputs.cluster_name == "nt548-dev-cluster" && data.terraform_remote_state.core.outputs.account_id == var.aws_account_id
      error_message = "This add-ons root is restricted to the shared dev cluster."
    }
  }
}

locals {
  rbac_documents = [for document in split("\n---", file("${path.module}/../../../../k8s-manifests/access/eks-deployer-rbac.yaml")) : yamldecode(document)]
  rbac = { for document in local.rbac_documents :
    "${document.kind}-${lookup(document.metadata, "namespace", "cluster")}-${document.metadata.name}" => document
  }
}

resource "kubernetes_manifest" "deployer_rbac" {
  for_each = local.rbac
  manifest = each.value
  depends_on = [
    kubernetes_namespace_v1.app,
    helm_release.argo_rollouts,
    helm_release.ingress_nginx,
    helm_release.prometheus
  ]
}
