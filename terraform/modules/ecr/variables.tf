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

variable "repository_names" {
  description = "Danh sách tên các ECR repositories cần tạo"
  type        = list(string)
  default     = ["frontend", "backend"]
}

variable "image_tag_mutability" {
  description = "Cho phép ghi đè image tag hay không (MUTABLE hoặc IMMUTABLE)"
  type        = string
  default     = "MUTABLE"
}

variable "scan_on_push" {
  description = "Tự động quét lỗ hổng bảo mật khi push image"
  type        = bool
  default     = true
}

variable "max_image_count" {
  description = "Số lượng image tối đa giữ lại trong kho (để tiết kiệm chi phí lưu trữ)"
  type        = number
  default     = 10
}

variable "tags" {
  description = "Các tags bổ sung"
  type        = map(string)
  default     = {}
}

variable "expire_tagged_images" {
  description = "Legacy count-based tagged expiry; disable for environments needing rollback retention."
  type        = bool
  default     = true
}

variable "untagged_retention_days" {
  type    = number
  default = 7
}
