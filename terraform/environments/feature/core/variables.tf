variable "aws_account_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.aws_account_id))
    error_message = "Supply the dedicated test account ID."
  }
}

variable "provisioner_principal_arn" {
  description = "IAM role/user ARN for the admin applying both core and add-ons; never an STS session ARN."
  type        = string
  validation {
    condition     = can(regex("^arn:aws:iam::[0-9]{12}:(role|user)/.+$", var.provisioner_principal_arn))
    error_message = "Use an IAM role/user ARN, not an assumed-role session ARN."
  }
}

variable "ci_principal_arn" {
  description = "Optional existing CI IAM role/user. Null creates a dedicated assumable role."
  type        = string
  default     = null
  validation {
    condition     = var.ci_principal_arn == null ? true : can(regex("^arn:aws:iam::[0-9]{12}:(role|user)/.+$", var.ci_principal_arn))
    error_message = "Use an IAM role/user ARN."
  }
}

variable "attach_existing_ci_policies" {
  description = "Explicit opt-in before attaching lab policies to an existing IAM principal."
  type        = bool
  default     = false
}

variable "public_access_cidrs" {
  description = "Explicitly approved CIDRs that can reach the EKS public API, including the chosen runner network."
  type        = list(string)
  validation {
    condition     = length(var.public_access_cidrs) > 0 && alltrue([for cidr in var.public_access_cidrs : can(cidrnetmask(cidr))])
    error_message = "Supply at least one valid approved IPv4 CIDR; there is no implicit public-open default in this root."
  }
}

variable "node_instance_types" {
  type    = list(string)
  default = ["c7i-flex.large"]
}
