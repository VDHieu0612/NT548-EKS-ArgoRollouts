# Standard Kubernetes resources only, so planning does not need custom Rollout CRDs.
resource "kubernetes_namespace_v1" "app" {
  metadata { name = "app" }
  lifecycle {
    precondition {
      condition     = data.terraform_remote_state.core.outputs.cluster_name == "nt548-rollouts-lab-cluster"
      error_message = "This add-ons root is restricted to the isolated feature cluster."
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
    helm_release.ingress_nginx
  ]
}
