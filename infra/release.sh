#!/bin/bash
# Run only via the bounded SSM command document in terraform/deployment.tf.
set -euo pipefail

pull_candidate() {
  [[ -f /etc/cloudpulse/ready ]] || { echo "Wait for cloud-init to finish." >&2; return 1; }
  # Keep the short-lived ECR password in a private, temporary directory.
  export DOCKER_CONFIG
  DOCKER_CONFIG=$(mktemp -d /run/cloudpulse.XXXXXX) || return 1
  trap 'rm -f "$DOCKER_CONFIG/config.json"; rmdir "$DOCKER_CONFIG"' EXIT
  aws ecr get-login-password --region "$AWS_REGION" |
    docker login --username AWS --password-stdin "${REPOSITORY%%/*}" || return 1
  docker pull "$REPOSITORY:$1"
}

start_candidate() {
  docker run -d --name cloudpulse --user 10001:10001 --restart unless-stopped \
    --cap-drop=ALL --security-opt no-new-privileges:true --pids-limit 256 \
    --log-opt max-size=10m --log-opt max-file=3 \
    --publish 127.0.0.1:8100:8100 \
    --mount type=bind,src=/var/lib/cloudpulse,dst=/app/apps/api/.data \
    --mount type=bind,src=/etc/cloudpulse/cloudpulse_admin,dst=/run/secrets/cloudpulse_admin,readonly \
    --mount type=bind,src=/etc/cloudpulse/cloudpulse_viewer,dst=/run/secrets/cloudpulse_viewer,readonly \
    --label "org.opencontainers.image.revision=$1" \
    --env CLOUDPULSE_AUTH=required --env "CLOUDPULSE_REVISION=$1" "$REPOSITORY:$1"
}

wait_for_revision() {
  local attempt
  for attempt in {1..45}; do
    if curl -fs --noproxy '*' --max-time 3 http://127.0.0.1:8100/health |
      python3 -c 'import json,sys
d=json.load(sys.stdin)
sys.exit(0 if (d.get("service"),d.get("status"),d.get("revision")) == ("cloudpulse-api","ok",sys.argv[1]) else 1)' "$1" 2>/dev/null
    then
      return 0
    fi
    sleep 2
  done
  echo "Health or revision check failed." >&2
  return 1
}

record_release() {
  # Read the token only inside the container. Neither stdout nor argv contains it.
  docker exec cloudpulse python3 -c '
import json, pathlib, sys, urllib.request
token = pathlib.Path("/run/secrets/cloudpulse_admin").read_text().strip()
body = json.dumps({"action":sys.argv[1], "revision":sys.argv[2]}).encode()
request = urllib.request.Request("http://127.0.0.1:8100/api/v1/releases", data=body,
    headers={"Content-Type":"application/json","Authorization":"Bearer "+token})
with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=10) as response:
    sys.exit(0 if 200 <= response.status < 300 else 1)
' "$1" "$2"
}

previous_revision() {
  local saved running
  saved=$(docker ps -aq --filter 'name=^/cloudpulse-recovery$') || return 1
  if [[ -n $saved ]]; then
    echo "Interrupted release. Inspect cloudpulse-recovery before retrying." >&2
    return 1
  fi
  running=$(docker ps -aq --filter 'name=^/cloudpulse$') || return 1
  if [[ -n $running ]]; then
    docker inspect cloudpulse |
      python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["Config"]["Labels"]["org.opencontainers.image.revision"])'
  fi
}

rollout() {
  local action=$1 revision=$2 previous
  [[ $action == deploy || $action == rollback ]] && [[ $revision =~ ^[a-f0-9]{40}$ ]] || return 2
  previous=$(previous_revision) || return 1
  [[ -z $previous || $previous =~ ^[a-f0-9]{40}$ ]] || return 2
  pull_candidate "$revision" || return 1
  # Never run two independent samplers on one SQLite database.
  if [[ -n $previous ]]; then
    docker stop --time 30 cloudpulse || return 1
    if ! docker rename cloudpulse cloudpulse-recovery; then
      docker start cloudpulse
      return 1
    fi
  fi
  if start_candidate "$revision" && wait_for_revision "$revision" && record_release "$action" "$revision"; then
    if [[ -n $previous ]]; then docker rm cloudpulse-recovery || return 1; fi
    echo "Verified $action $revision"
    return 0
  fi

  echo "Release failed. Removing the candidate." >&2
  local candidate
  candidate=$(docker ps -aq --filter 'name=^/cloudpulse$') || return 1
  if [[ -n $candidate ]]; then docker rm -f cloudpulse || return 1; fi
  if [[ -n $previous ]]; then
    docker rename cloudpulse-recovery cloudpulse || return 1
    docker start cloudpulse || return 1
    wait_for_revision "$previous" || return 1
    record_release rollback "$previous" || return 1
    echo "Restored $previous" >&2
  fi
  return 1
}
