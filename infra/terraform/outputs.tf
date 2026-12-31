output "production_variables" {
  description = "Set these five non-secret variables in GitHub's protected production environment."
  value = {
    AWS_REGION      = var.region
    AWS_ROLE_ARN    = awscc_iam_role.publisher.arn
    EC2_INSTANCE_ID = awscc_ec2_instance.app.instance_id
    ECR_REPOSITORY  = awscc_ecr_repository.app.repository_uri
    SSM_DOCUMENT    = awscc_ssm_document.release.name
  }
}
