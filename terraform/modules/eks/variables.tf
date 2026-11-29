variable "project_name" {
  description = "Tên dự án"
  type        = string
  default     = "nt548"
}

variable "environment" {
  description = "Môi trường triển khai"
  type        = string
  default     = "dev"
}

variable "kubernetes_version" {
  description = "Phiên bản Kubernetes cho cụm EKS"
  type        = string
  default     = "1.34"
}

variable "vpc_id" {
  description = "ID của VPC"
  type        = string
}

variable "subnet_ids" {
  description = "Danh sách Subnet IDs để EKS đặt mạng và chạy node"
  type        = list(string)
}

variable "node_instance_types" {
  description = "Loại máy chủ EC2 cho Node Group"
  type        = list(string)
  default     = ["c7i-flex.large"]
}

variable "node_desired_size" {
  description = "Số lượng node mong muốn chạy thực tế"
  type        = number
  default     = 2
}

variable "node_min_size" {
  description = "Số lượng node tối thiểu (có thể scale về 0 khi không dùng)"
  type        = number
  default     = 0
}

variable "node_max_size" {
  description = "Số lượng node tối đa khi mở rộng"
  type        = number
  default     = 3
}

variable "tags" {
  description = "Tags bổ sung"
  type        = map(string)
  default     = {}
}

variable "authentication_mode" {
  type    = string
  default = "CONFIG_MAP"
  validation {
    condition     = contains(["CONFIG_MAP", "API_AND_CONFIG_MAP", "API"], var.authentication_mode)
    error_message = "Unsupported EKS authentication mode."
  }
}

variable "bootstrap_creator_admin_permissions" {
  type    = bool
  default = true
}

variable "access_principals" {
  type = map(object({
    principal_arn     = string
    kubernetes_groups = list(string)
    administrator     = bool
  }))
  default = {}
}

variable "public_access_cidrs" {
  type    = list(string)
  default = ["0.0.0.0/0"]
}

variable "node_ami_type" {
  type    = string
  default = null
}
