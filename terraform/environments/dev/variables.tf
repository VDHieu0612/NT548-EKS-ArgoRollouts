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
