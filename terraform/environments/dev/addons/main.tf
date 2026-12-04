variable "grafana_admin_password" {
  type      = string
  sensitive = true
  validation {
    condition     = length(var.grafana_admin_password) >= 12
    error_message = "Provide a demo admin password of at least 12 characters via TF_VAR_grafana_admin_password."
  }
}

resource "helm_release" "argo_rollouts" {
  name             = "argo-rollouts"
  repository       = "https://argoproj.github.io/argo-helm"
  chart            = "argo-rollouts"
  namespace        = "argo-rollouts"
  version          = "2.37.7"
  create_namespace = true
  wait             = true
  timeout          = 600
  set {
    name  = "dashboard.enabled"
    value = "true"
  }
}

resource "helm_release" "prometheus" {
  name             = "prometheus"
  repository       = "https://prometheus-community.github.io/helm-charts"
  chart            = "kube-prometheus-stack"
  namespace        = "monitoring"
  version          = "61.3.2"
  create_namespace = true
  timeout          = 900
  # YAML encoding accepts punctuation without Helm --set comma escaping issues.
  values = [yamlencode({ grafana = { adminPassword = var.grafana_admin_password } })]
  set {
    name  = "prometheus.prometheusSpec.serviceMonitorSelectorNilUsesHelmValues"
    value = "false"
  }
}

resource "helm_release" "ingress_nginx" {
  name             = "ingress-nginx"
  repository       = "https://kubernetes.github.io/ingress-nginx"
  chart            = "ingress-nginx"
  namespace        = "ingress-nginx"
  version          = "4.15.1"
  create_namespace = true
  timeout          = 900
  set {
    name  = "controller.service.type"
    value = "LoadBalancer"
  }
}
