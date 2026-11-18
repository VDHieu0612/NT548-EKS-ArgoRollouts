output "vpc_id" {
  description = "ID của VPC"
  value       = aws_vpc.main.id
}

output "vpc_cidr_block" {
  description = "CIDR block của VPC"
  value       = aws_vpc.main.cidr_block
}

output "public_subnet_ids" {
  description = "Danh sách ID các Public Subnets"
  value       = aws_subnet.public[*].id
}

output "private_subnet_ids" {
  description = "Danh sách ID các Private Subnets"
  value       = aws_subnet.private[*].id
}

output "nat_gateway_ids" {
  description = "Danh sách ID của NAT Gateway"
  value       = aws_nat_gateway.main[*].id
}
