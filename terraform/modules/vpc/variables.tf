variable "project_name" {
  description = "Tên dự án"
  type        = string
  default     = "nt548"
}

variable "environment" {
  description = "Môi trường triển khai (dev, staging, prod)"
  type        = string
  default     = "dev"
}

variable "vpc_cidr" {
  description = "Dải CIDR cho VPC"
  type        = string
  default     = "10.0.0.0/16"
}

variable "availability_zones" {
  description = "Danh sách Availability Zones"
  type        = list(string)
  default     = ["us-east-1a", "us-east-1b"]
}

variable "public_subnet_cidrs" {
  description = "Danh sách CIDR cho các Public Subnets"
  type        = list(string)
  default     = ["10.0.1.0/24", "10.0.2.0/24"]
}

variable "private_subnet_cidrs" {
  description = "Danh sách CIDR cho các Private Subnets"
  type        = list(string)
  default     = ["10.0.10.0/24", "10.0.20.0/24"]
}

variable "enable_nat_gateway" {
  description = "Bật/Tắt NAT Gateway cho Private Subnets"
  type        = bool
  default     = true
}

variable "single_nat_gateway" {
  description = "Chỉ dùng 1 NAT Gateway duy nhất để tiết kiệm chi phí"
  type        = bool
  default     = true
}

variable "tags" {
  description = "Các tags bổ sung gắn cho tài nguyên"
  type        = map(string)
  default     = {}
}
