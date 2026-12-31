# No provider authentication, API calls, instance creation or state writes.
mock_provider "awscc" {
  override_during = plan

  mock_resource "awscc_ecr_repository" {
    defaults = {
      arn            = "arn:aws:ecr:us-east-1:123456789012:repository/cloudpulse"
      repository_uri = "123456789012.dkr.ecr.us-east-1.amazonaws.com/cloudpulse"
    }
  }
  mock_resource "awscc_ec2_instance" {
    defaults = {
      instance_id = "i-00000000000000001"
    }
  }
}

variables {
  ami_id              = "ami-00000000000000001"
  github_provider_arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com"
}

run "private_release" {
  command = plan

  assert {
    condition = (
      length(awscc_ec2_security_group.private.security_group_ingress) == 0 &&
      length(awscc_ec2_security_group.private.security_group_egress) == 1 &&
      one(awscc_ec2_security_group.private.security_group_egress).from_port == 443 &&
      one(awscc_ec2_security_group.private.security_group_egress).to_port == 443
    )
    error_message = "The instance must have no inbound rules and only HTTPS egress."
  }

  assert {
    condition = (
      awscc_ec2_instance.app.metadata_options.http_tokens == "required" &&
      awscc_ec2_instance.app.metadata_options.http_put_response_hop_limit == 1 &&
      one(awscc_ec2_instance.app.block_device_mappings).ebs.encrypted &&
      awscc_ecr_repository.app.image_tag_mutability == "IMMUTABLE" &&
      awscc_ecr_repository.app.image_scanning_configuration.scan_on_push
    )
    error_message = "Require IMDSv2, encrypted storage, immutable tags and scanning."
  }

  assert {
    condition = (
      jsondecode(awscc_iam_role.publisher.assume_role_policy_document).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"] == "repo:${var.repository}:environment:production" &&
      jsondecode(awscc_iam_role.publisher.assume_role_policy_document).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:aud"] == "sts.amazonaws.com" &&
      jsondecode(one(awscc_iam_role.publisher.policies).policy_document).Statement[2].Action == "ssm:SendCommand" &&
      jsondecode(one(awscc_iam_role.publisher.policies).policy_document).Statement[2].Resource == [
        "arn:aws:ssm:us-east-1:123456789012:document/CloudPulseRelease",
        "arn:aws:ec2:us-east-1:123456789012:instance/i-00000000000000001"
      ]
    )
    error_message = "Only the protected GitHub environment may invoke the release document on this instance."
  }

  assert {
    condition = (
      jsondecode(awscc_ssm_document.release.content).parameters.Revision.allowedPattern == "^[0-9a-f]{40}$" &&
      jsondecode(awscc_ssm_document.release.content).parameters.Action.allowedValues == ["deploy", "rollback"] &&
      strcontains(awscc_ssm_document.release.content, "127.0.0.1:8100:8100") &&
      strcontains(awscc_ssm_document.release.content, "CLOUDPULSE_AUTH=required")
    )
    error_message = "Require bounded release parameters, host loopback binding and application auth."
  }
}

run "reject_wildcard_repository" {
  command = plan
  variables {
    repository = "someone/*"
  }
  expect_failures = [var.repository]
}

run "reject_cross_account_provider" {
  command = plan
  variables {
    github_provider_arn = "arn:aws:iam::987654321000:oidc-provider/token.actions.githubusercontent.com"
  }
  expect_failures = [awscc_iam_role.publisher]
}
