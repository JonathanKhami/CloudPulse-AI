# Outbound internet for Systems Manager, ECR, updates and the AL2023 package mirror.
# There is no load balancer, NAT gateway, SSH key or ingress rule.
locals {
  tags = [{ key = "Project", value = "CloudPulse" }]
}

resource "awscc_ec2_vpc" "app" {
  cidr_block           = "10.64.0.0/24"
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = local.tags
}

resource "awscc_ec2_subnet" "app" {
  vpc_id                  = awscc_ec2_vpc.app.vpc_id
  cidr_block              = "10.64.0.0/26"
  map_public_ip_on_launch = true
  tags                    = local.tags
}

resource "awscc_ec2_internet_gateway" "app" {
  tags = local.tags
}

resource "awscc_ec2_vpc_gateway_attachment" "app" {
  internet_gateway_id = awscc_ec2_internet_gateway.app.internet_gateway_id
  vpc_id              = awscc_ec2_vpc.app.vpc_id
}

resource "awscc_ec2_route_table" "app" {
  vpc_id = awscc_ec2_vpc.app.vpc_id
  tags   = local.tags
}

resource "awscc_ec2_route" "outbound" {
  depends_on             = [awscc_ec2_vpc_gateway_attachment.app]
  route_table_id         = awscc_ec2_route_table.app.route_table_id
  gateway_id             = awscc_ec2_internet_gateway.app.internet_gateway_id
  destination_cidr_block = "0.0.0.0/0"
}

resource "awscc_ec2_subnet_route_table_association" "app" {
  route_table_id = awscc_ec2_route_table.app.route_table_id
  subnet_id      = awscc_ec2_subnet.app.subnet_id
}

resource "awscc_ec2_security_group" "private" {
  vpc_id                 = awscc_ec2_vpc.app.vpc_id
  group_description      = "CloudPulse - no inbound, use Session Manager"
  security_group_ingress = []
  security_group_egress = [{
    ip_protocol = "tcp"
    from_port   = 443
    to_port     = 443
    cidr_ip     = "0.0.0.0/0"
  }]
  tags = local.tags
}
