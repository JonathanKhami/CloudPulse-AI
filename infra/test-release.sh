#!/bin/bash
# Harness for the actual SSM rollout. Stub all network, Docker and sleep calls.
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=infra/release.sh
source ./release.sh
temp_dir=$(mktemp -d)
trap 'rm -f "$temp_dir/log" "$temp_dir/out"; rmdir "$temp_dir"' EXIT
log=$temp_dir/log
old=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
next=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
REPOSITORY=example.invalid/cloudpulse
active=
recovery=
fault=

pull_candidate() {
  echo "pull $1" >> "$log"
  [[ $fault != pull ]]
}

docker() {
  case "$1" in
    ps)
      if [[ $* == *recovery* ]]; then echo "$recovery"; else echo "$active"; fi ;;
    inspect)
      printf '[{"Config":{"Labels":{"org.opencontainers.image.revision":"%s"}}}]\n' "$active" ;;
    stop|start) echo "$*" >> "$log" ;;
    rename)
      echo "$*" >> "$log"
      if [[ $2 == cloudpulse ]]; then
        [[ $fault != rename ]] || return 1
        recovery=$active
        active=
      else
        active=$recovery
        recovery=
      fi ;;
    run)
      [[ -z $active && $* == *"--user 10001:10001"* &&
        $* == *"127.0.0.1:8100:8100"* && $* == *"CLOUDPULSE_AUTH=required"* &&
        $* == *"CLOUDPULSE_REVISION=$next"* && $* == *"$REPOSITORY:$next" ]] || exit 90
      echo "run $next" >> "$log"
      [[ $fault != run ]] || return 1
      active=$next ;;
    exec)
      [[ $2 == cloudpulse && $3 == python3 && $7 == "$active" ]] || exit 91
      echo "record $6 $7" >> "$log"
      [[ $fault != record || $active != "$next" ]] ;;
    rm)
      echo "$*" >> "$log"
      if [[ $2 == -f ]]; then active=; else recovery=; fi ;;
    *) exit 92 ;;
  esac
}

sleep() { :; }
curl() {
  local revision=$active
  if [[ $fault == stale && $active == "$next" ]]; then revision=$old; fi
  printf '{"service":"cloudpulse-api","status":"ok","revision":"%s"}\n' "$revision"
}

run_case() {
  active=$1
  recovery=$2
  fault=$3
  : > "$log"
  local result=0
  rollout "$4" "$5" > "$temp_dir/out" 2>&1 || result=$?
  if [[ $result != "$6" || $active != "$7" || $recovery != "$8" ]]; then
    cat "$log" "$temp_dir/out" >&2
    echo "Unexpected outcome for $*" >&2
    exit 1
  fi
}

run_case '' '' none deploy "$next" 0 "$next" ''
grep -Fxq "record deploy $next" "$log"
run_case "$old" '' none rollback "$next" 0 "$next" ''
grep -Fxq "record rollback $next" "$log"
grep -Fxq "rm cloudpulse-recovery" "$log"
for fault in run stale record; do
  run_case "$old" '' "$fault" deploy "$next" 1 "$old" ''
  grep -Fxq "start cloudpulse" "$log"
  grep -Fxq "record rollback $old" "$log"
  grep -Fxq "Restored $old" "$temp_dir/out"
done
run_case "$old" '' rename deploy "$next" 1 "$old" ''
grep -Fxq "start cloudpulse" "$log"
run_case '' '' record deploy "$next" 1 '' ''
run_case "$old" '' pull deploy "$next" 1 "$old" ''
[[ $(cat "$log") == "pull $next" ]]
run_case "$old" "$next" none deploy "$next" 1 "$old" "$next"
[[ ! -s $log ]]
run_case "$old" '' none deploy latest 2 "$old" ''
[[ ! -s $log ]]
run_case "$old" '' none restart "$next" 2 "$old" ''
[[ ! -s $log ]]
echo "Release and recovery scenarios passed."
