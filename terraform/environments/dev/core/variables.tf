variable "aws_account_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.aws_account_id))
    error_message = "Supply the shared AWS Personal account ID."
  }
}
variable "provisioner_principal_arn" {
  description = "Trusted IAM role/user applying both roots; never an STS session ARN or CI role."
  type        = string
  validation {
    condition     = can(regex("^arn:aws:iam::[0-9]{12}:(role|user)/.+$", var.provisioner_principal_arn))
    error_message = "Use an IAM role/user ARN, not an assumed-role session ARN."
  }
}
variable "github_repository" {
  description = "Exact OWNER/REPOSITORY name without IDs; review this and both immutable IDs on rename/transfer."
  type        = string
  default     = "VDHieu0612/NT548-EKS-ArgoRollouts"
  validation {
    condition     = can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", var.github_repository))
    error_message = "Use an exact OWNER/REPOSITORY without wildcards."
  }
}
variable "github_repository_owner_id" {
  description = "Immutable numeric GitHub repository owner ID, not an AWS account ID."
  type        = string
  default     = "181483534"
  nullable    = false
  validation {
    condition     = can(regex("^[1-9][0-9]*$", var.github_repository_owner_id))
    error_message = "Supply the exact positive numeric GitHub owner ID without wildcards."
  }
}
variable "github_repository_id" {
  description = "Immutable numeric GitHub repository ID; review explicitly if the repository is recreated."
  type        = string
  default     = "1460299634"
  nullable    = false
  validation {
    condition     = can(regex("^[1-9][0-9]*$", var.github_repository_id))
    error_message = "Supply the exact positive numeric GitHub repository ID without wildcards."
  }
}
variable "existing_github_oidc_provider_arn" {
  description = "Reuse an account-wide provider without managing it. Null creates one; check for an existing provider first."
  type        = string
  default     = null
}
variable "public_access_cidrs" {
  description = "Explicit approved EKS public API CIDRs including the chosen runner network; no implicit open default."
  type        = list(string)
  validation {
    condition     = length(var.public_access_cidrs) > 0 && alltrue([for cidr in var.public_access_cidrs : can(cidrnetmask(cidr))])
    error_message = "Supply at least one valid approved IPv4 CIDR."
  }
}
variable "node_instance_types" {
  type    = list(string)
  default = ["c7i-flex.large"]
}
