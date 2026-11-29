################################################################################
# Amazon ECR Repositories
################################################################################
resource "aws_ecr_repository" "main" {
  count                = length(var.repository_names)
  name                 = "${var.project_name}/${var.repository_names[count.index]}"
  image_tag_mutability = var.image_tag_mutability

  image_scanning_configuration {
    scan_on_push = var.scan_on_push
  }

  tags = merge(var.tags, {
    Name        = "${var.project_name}-${var.repository_names[count.index]}"
    Environment = var.environment
  })
}

################################################################################
# Lifecycle Policy (Tự động dọn dẹp image cũ để tiết kiệm dung lượng và chi phí)
################################################################################
resource "aws_ecr_lifecycle_policy" "main" {
  count      = length(var.repository_names)
  repository = aws_ecr_repository.main[count.index].name

  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = var.expire_tagged_images ? "Legacy image-count retention" : "Expire only untagged images; retain all SHA images for rollback"
        selection = merge({
          tagStatus   = var.expire_tagged_images ? "any" : "untagged"
          countType   = var.expire_tagged_images ? "imageCountMoreThan" : "sinceImagePushed"
          countNumber = var.expire_tagged_images ? var.max_image_count : var.untagged_retention_days
        }, var.expire_tagged_images ? {} : { countUnit = "days" })
        action = {
          type = "expire"
        }
      }
    ]
  })
}
