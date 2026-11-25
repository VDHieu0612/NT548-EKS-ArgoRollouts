variable "aws_region" {
  description = "AWS Region để triển khai"
  type        = string
  default     = "us-east-1"
}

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

variable "grafana_admin_password" {
  description = "Mật khẩu đăng nhập Grafana"
  type        = string
  default     = "admin123"
  sensitive   = true
}
