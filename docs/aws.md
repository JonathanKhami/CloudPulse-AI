# Optional private CloudPulse deployment on AWS

For monitoring your Mac, start with the [local instructions](../README.md). This deployment runs one container on EC2. Local readings describe the server's container view. To report your Mac's readings, [register the device](devices.md) and run its agent through the active tunnel at `http://127.0.0.1:18100`.

Terraform creates a dedicated VPC, one subnet, outbound routing, IAM roles, a private ECR repository, a Systems Manager (SSM) command document and one Amazon Linux 2023 instance. A public IPv4 address provides outbound networking. The security group allows no inbound traffic and limits outbound TCP to 443. Docker publishes only on host loopback. Session Manager tunnels provide browser access. There is no public dashboard, SSH key, load balancer or NAT gateway.

**Review costs first.** In US East (N. Virginia), an illustrative 730-hour month at $0.0208/hour for Linux t3.small, $0.005/hour for a public IPv4 address and $0.08/GB-month for 20 GB of gp3 comes to about **$20.43/month** before ECR image storage, optional enhanced scanning, snapshots, data transfer, logs, taxes and GitHub Actions usage. Check the [AWS Pricing Calculator](https://calculator.aws/) for your account and region and set a budget alert. An alert cannot cap spending. Stopping the instance leaves storage charges.

## Validate offline

After Terraform has downloaded the pinned provider, these checks use mocks. They require no AWS credentials. Run from the repository root with Terraform 1.12.2, Bash and Python 3.

```sh
bash infra/test-release.sh
cd infra/terraform
terraform fmt -check -recursive
terraform init -backend=false -input=false
terraform validate
terraform test
```

The tests plan a sample deployment, reject wildcard repository names and reject cross-account trust. The shell suite rehearses successful releases, failed pulls, bad health responses, failed recording and automatic recovery. Actual AWS permissions, startup, networking and GitHub approval need a separately approved live exercise.

## Prepare a protected environment

1. Protect the GitHub repository's `main` branch. Review changes to workflows, build scripts, dependencies, infrastructure and Docker files. Under **Settings → Environments**, create `production`. Allow deployments only from the selected **branch** `main`. Add required reviewers, prevent self-review and disable bypass where available. Verify a second reviewer can approve. Leave deployment disabled if the repository plan lacks those protections.
2. In the chosen AWS account, verify the existing IAM OIDC provider for `https://token.actions.githubusercontent.com` with audience `sts.amazonaws.com`. Follow [GitHub’s AWS OIDC guide](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws) if you need to register one. The stack expects this shared provider to exist. Trust matches the exact repository and environment. The environment's branch restriction is essential because this OIDC subject omits the branch.
3. Use a separate, short-lived provisioning identity with the required AWS Cloud Control, EC2, IAM, ECR and SSM permissions. The Actions role can publish images to this repository and request the fixed SSM document on this instance. It cannot provision the stack. Anyone authorized to publish and run an image can access application data and keys through that image. Reserve deployment approval for trusted reviewers.
4. Install AWS CLI v2 and the [Session Manager plugin](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html) for your Mac. Authenticate using your organization's approved AWS profile. Use one stack per account and region because repository and document names are fixed.

## Review the real plan

From `infra/terraform`, choose the deployment region, check the account ID and look up the **standard x86_64** AL2023 image. Inspect the AMI owner, architecture and release before pinning it.

```sh
export AWS_REGION=us-east-1
aws sts get-caller-identity
ami=$(aws ssm get-parameter \
  --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 \
  --query Parameter.Value --output text)
aws ec2 describe-images --owners amazon --image-ids "$ami" \
  --query 'Images[*].[ImageId,Name,Architecture,RootDeviceName]'
```

Create a local `terraform.tfvars` using the reviewed values. Replace both placeholder IDs. Check the repository spelling and case.

```hcl
region              = "us-east-1"
ami_id              = "ami-REPLACE_WITH_REVIEWED_ID"
repository          = "JonathanKhami/CloudPulse-AI"
github_provider_arn = "arn:aws:iam::ACCOUNT_ID:oidc-provider/token.actions.githubusercontent.com"
```

Terraform uses local state by default. Keep the state, plans and variable files private on encrypted storage, backed up and out of Git. For shared operation configure a locked, encrypted remote backend first.

```sh
terraform init
terraform plan -out=review.tfplan
terraform show review.tfplan
```

Review the account, permissions, CIDRs, costs, AMI and any replacements. **Only after approval**, the following command provisions billable resources using that saved plan.

```sh
terraform apply review.tfplan
terraform output production_variables
```

Copy the five values into **production → Environment variables** on GitHub, using the exact names `AWS_REGION`, `AWS_ROLE_ARN`, `EC2_INSTANCE_ID`, `ECR_REPOSITORY` and `SSM_DOCUMENT`. GitHub uses short-lived OIDC credentials. Application keys are generated once on the host and stay out of Terraform and GitHub.

## First release

In the same directory, check that the instance appears online in Systems Manager. An authorized host administrator can verify startup with a shell session.

```sh
instance=$(terraform output -json production_variables | python3 -c 'import json,sys; print(json.load(sys.stdin)["EC2_INSTANCE_ID"])')
aws ssm start-session --target "$instance"
```

On the instance, run `sudo cloud-init status --wait` and `sudo test -f /etc/cloudpulse/ready && echo ready`. Resolve startup failures before requesting deployment. Type `exit` to return to the Mac.

Open **Actions → AWS release → Run workflow** on `main`, choose **deploy** and leave the revision blank. CI must pass and the production reviewer must approve. The workflow checks the environment rule, builds the web bundle and Docker image, runs the image smoke test and pushes the immutable commit tag to ECR. Scan-on-push results are asynchronous. Review the findings separately.

Systems Manager pulls the image before stopping the old container. It verifies the service, status and exact revision on `/health`, then records the release via the authenticated API. The job waits for SSM success. The host serializes releases and runs just one sampler against SQLite. Expect brief downtime.

## Connect from your Mac

Use the same Terminal session with `$instance` set. Keep it open while using the dashboard.

```sh
aws ssm start-session --target "$instance" \
  --document-name AWS-StartPortForwardingSession \
  --parameters '{"portNumber":["8100"],"localPortNumber":["18100"]}'
```

Open [127.0.0.1 on port 18100](http://127.0.0.1:18100). A trusted administrator can retrieve the viewer key from `/etc/cloudpulse/cloudpulse_viewer` or the administrator key from `/etc/cloudpulse/cloudpulse_admin` through a private host session. Use a secure secret handoff. Avoid displaying keys in logged sessions, terminal recordings, screenshots or chat. Prefer the viewer role for daily use. Restrict viewer IAM access to the forwarding document and target instance. Full SSM shell access grants powerful host privileges.

From another Mac terminal, verify the revision and unauthenticated denial.

```sh
curl -fsS http://127.0.0.1:18100/health
curl -s -o /dev/null -w '%{http_code}\\n' http://127.0.0.1:18100/api/v1/releases
```

Expect `cloudpulse-api`, status `ok`, the approved SHA and HTTP 401 on the second request. Sign in to check the deployment timeline, revision and UTC time. Sign out before closing the tunnel with **Ctrl+C**. Use a trusted local machine and a dedicated browser profile because loopback cookies are shared across ports. Keep all application endpoints behind the tunnel.

## Rehearse recovery

- On a disposable stack, deploy two reviewed, schema-compatible commits A then B. Record both SHAs. Run **AWS release** from `main` with **rollback** and A's full 40-character lowercase SHA. After review, verify A at `/health`, a rollback event and retained historical readings. Rollback requires the original image to remain in ECR. It skips building and publishing. If a push succeeded but activation failed, use the same path to retry the existing tag.
- A failed start, revision check or release write triggers removal of the candidate and an attempt to restore the previous container. The workflow still reports failure. First deployment has no fallback. A cancelled workflow can leave an SSM command running. Check its ID in Systems Manager before retrying. An interrupted operation that leaves `cloudpulse-recovery` blocks further releases. Inspect both containers and the database before manual recovery.
- Image rollback does **not** reverse database migrations. Stop writes and take a tested encrypted backup before changing schemas, replacing the instance or rotating keys. SQLite data lives in `/var/lib/cloudpulse`. Both root-disk data and `/etc/cloudpulse` are lost on termination. For key rotation replace both keys with distinct 32-byte random values encoded as lowercase hex, owner 10001 and mode 0400, then recreate the container to refresh its read-only mounts and sessions.
- This is a single-host deployment without high availability, automated backups, per-person identities or automated disk cleanup. Track space with `df -h` and `sudo docker system df`. Review old unused images periodically and preserve known-good ECR tags. Reapply infrastructure changes separately when the release script changes. Cloud-init normally runs only on first boot.

## Teardown

1. Disable releases, stop active sessions and verify backups. Include any data and keys needed for recovery. Check for active SSM commands.
2. Review the ECR repository, export required images and explicitly delete the remaining images in the AWS console after approval. Terraform refuses to delete a nonempty repository.
3. In a local working copy, change the instance's `prevent_destroy` in `main.tf` to `false` only for the approved teardown. From `infra/terraform`, run `terraform plan -destroy -out=destroy.tfplan` and `terraform show destroy.tfplan`. Verify the account, region and every deletion. Applying this plan terminates the instance and deletes its root disk.
4. After confirming the destructive plan, run `terraform apply destroy.tfplan`. Check `terraform state list` and the AWS console for leftovers. Restore the local guard, clear the five GitHub variables and check for retained snapshots, logs or other billable storage. The shared OIDC provider remains in the account.
