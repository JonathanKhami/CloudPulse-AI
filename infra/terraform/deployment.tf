locals {
  account_id = split(":", awscc_ecr_repository.app.arn)[4]
  command    = "CloudPulseRelease"
}

# The GitHub role cannot send arbitrary shell commands. The document is
# provisioned separately and the only parameters are an action and commit SHA.
resource "awscc_ssm_document" "release" {
  name            = local.command
  document_type   = "Command"
  document_format = "JSON"
  target_type     = "/AWS::EC2::Instance"
  update_method   = "NewVersion"
  content = jsonencode({
    schemaVersion = "2.2"
    description   = "Activate a CloudPulse revision or restore a previously published image."
    parameters = {
      Action   = { type = "String", allowedValues = ["deploy", "rollback"] }
      Revision = { type = "String", allowedPattern = "^[0-9a-f]{40}$" }
    }
    mainSteps = [{
      action = "aws:runShellScript"
      name   = "release"
      inputs = {
        timeoutSeconds = "900"
        runCommand = [join("\n", [
          "bash <<'CLOUDPULSE_RELEASE'",
          file("${path.module}/../release.sh"),
          "export AWS_REGION='${var.region}' REPOSITORY='${awscc_ecr_repository.app.repository_uri}'",
          "exec 9>/run/cloudpulse-release.lock",
          "flock -n 9",
          "rollout '{{ Action }}' '{{ Revision }}'",
          "CLOUDPULSE_RELEASE"
        ])]
      }
    }]
  })
  tags = local.tags
}

resource "awscc_iam_role" "publisher" {
  assume_role_policy_document = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = var.github_provider_arn }
      Condition = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub" = "repo:${var.repository}:environment:production"
        }
      }
    }]
  })
  policies = [{
    policy_name = "PublishAndRelease"
    policy_document = jsonencode({
      Version = "2012-10-17"
      Statement = [
        {
          Effect   = "Allow"
          Action   = ["ecr:GetAuthorizationToken", "ssm:GetCommandInvocation"]
          Resource = "*"
        },
        {
          Effect = "Allow"
          Action = [
            "ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:CompleteLayerUpload",
            "ecr:DescribeImages", "ecr:GetDownloadUrlForLayer", "ecr:InitiateLayerUpload",
            "ecr:PutImage", "ecr:UploadLayerPart"
          ]
          Resource = awscc_ecr_repository.app.arn
        },
        {
          Effect = "Allow"
          Action = "ssm:SendCommand"
          Resource = [
            "arn:aws:ssm:${var.region}:${local.account_id}:document/${awscc_ssm_document.release.name}",
            "arn:aws:ec2:${var.region}:${local.account_id}:instance/${awscc_ec2_instance.app.instance_id}"
          ]
        }
      ]
    })
  }]

  lifecycle {
    precondition {
      condition     = split(":", var.github_provider_arn)[4] == local.account_id
      error_message = "Use a GitHub identity provider in the stack's own AWS account."
    }
  }
}
