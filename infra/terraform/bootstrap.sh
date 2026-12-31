#!/bin/bash
# Runs once via cloud-init. Credentials never pass through Terraform.
set -euo pipefail
umask 077
dnf -y install docker
systemctl enable --now docker amazon-ssm-agent
install -d -m 0700 /etc/cloudpulse
install -d -m 0700 -o 10001 -g 10001 /var/lib/cloudpulse
for role in admin viewer; do
  file="/etc/cloudpulse/cloudpulse_$role"
  if [[ ! -e "$file" ]]; then
    python3 -c 'import secrets; print(secrets.token_hex(32))' > "$file.new"
    chmod 0400 "$file.new"
    chown 10001:10001 "$file.new"
    mv "$file.new" "$file"
  fi
done
touch /etc/cloudpulse/ready
