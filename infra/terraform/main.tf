resource "awscc_ecr_repository" "app" {
  repository_name      = "cloudpulse"
  image_tag_mutability = "IMMUTABLE"
  empty_on_delete      = false
  encryption_configuration = {
    encryption_type = "AES256"
  }
  image_scanning_configuration = {
    scan_on_push = true
  }
  tags = local.tags
}

resource "awscc_iam_role" "instance" {
  assume_role_policy_document = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
  managed_policy_arns = ["arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"]
  policies = [{
    policy_name = "PullCloudPulse"
    policy_document = jsonencode({
      Version = "2012-10-17"
      Statement = [
        { Effect = "Allow", Action = "ecr:GetAuthorizationToken", Resource = "*" },
        {
          Effect   = "Allow"
          Action   = ["ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer", "ecr:BatchGetImage"]
          Resource = awscc_ecr_repository.app.arn
        }
      ]
    })
  }]
}

resource "awscc_iam_instance_profile" "app" {
  roles = [awscc_iam_role.instance.role_name]
}

resource "awscc_ec2_instance" "app" {
  depends_on = [
    awscc_ec2_route.outbound,
    awscc_ec2_subnet_route_table_association.app
  ]
  image_id             = var.ami_id
  instance_type        = "t3.small"
  credit_specification = { cpu_credits = "standard" }
  iam_instance_profile = awscc_iam_instance_profile.app.instance_profile_name
  subnet_id            = awscc_ec2_subnet.app.subnet_id
  security_group_ids   = [awscc_ec2_security_group.private.group_id]
  user_data            = filebase64("${path.module}/bootstrap.sh")
  metadata_options = {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
    instance_metadata_tags      = "disabled"
  }
  block_device_mappings = [{
    device_name = "/dev/xvda"
    ebs = {
      encrypted             = true
      volume_type           = "gp3"
      volume_size           = 20
      delete_on_termination = true
    }
  }]
  tags = concat(local.tags, [{ key = "Name", value = "cloudpulse" }])

  # SQLite and host secrets live on the root disk. Require explicit review of
  # any replacement. Terraform destroy also requires deliberate opt-in.
  lifecycle {
    prevent_destroy = true
  }
}
