#!/usr/bin/env bash
set -euo pipefail

INSTANCE_ID="${ML_INSTANCE_ID:-i-03f8ea9694ef6b3ef}"
AWS_REGION="${ML_AWS_REGION:-us-east-2}"
REMOTE_USER="${ML_REMOTE_USER:-ubuntu}"
REMOTE_PROJECT_DIR="${ML_REMOTE_PROJECT_DIR:-/home/ubuntu/digitization_server}"

if [[ $# -eq 0 ]]; then
  echo "Usage: $0 <remote ML command> [args ...]" >&2
  exit 2
fi

key_dir="$(mktemp -d)"
key_file="$key_dir/worker_key"
worker_started=false

cleanup() {
  status=$?
  rm -f "$key_file" "$key_file.pub"
  rmdir "$key_dir" 2>/dev/null || true
  if [[ "$worker_started" == true ]]; then
    echo "Stopping ML worker $INSTANCE_ID..."
    aws ec2 stop-instances --region "$AWS_REGION" --instance-ids "$INSTANCE_ID" >/dev/null || true
  fi
  exit "$status"
}
trap cleanup EXIT INT TERM

initial_state="$(aws ec2 describe-instances --region "$AWS_REGION" --instance-ids "$INSTANCE_ID" --query 'Reservations[0].Instances[0].State.Name' --output text)"
if [[ "$initial_state" == stopped ]]; then
  echo "Starting ML worker $INSTANCE_ID..."
  aws ec2 start-instances --region "$AWS_REGION" --instance-ids "$INSTANCE_ID" >/dev/null
  worker_started=true
elif [[ "$initial_state" == running ]]; then
  worker_started=true
else
  echo "Worker is in unsupported state: $initial_state" >&2
  exit 1
fi

for _ in {1..36}; do
  worker_state="$(aws ec2 describe-instances --region "$AWS_REGION" --instance-ids "$INSTANCE_ID" --query 'Reservations[0].Instances[0].State.Name' --output text)"
  [[ "$worker_state" == running ]] && break
  sleep 5
done
[[ "$worker_state" == running ]] || { echo "Worker did not start in time." >&2; exit 1; }

worker_ip="$(aws ec2 describe-instances --region "$AWS_REGION" --instance-ids "$INSTANCE_ID" --query 'Reservations[0].Instances[0].PrivateIpAddress' --output text)"
worker_az="$(aws ec2 describe-instances --region "$AWS_REGION" --instance-ids "$INSTANCE_ID" --query 'Reservations[0].Instances[0].Placement.AvailabilityZone' --output text)"
ssh-keygen -q -t ed25519 -N '' -f "$key_file"

for _ in {1..12}; do
  aws ec2-instance-connect send-ssh-public-key \
    --region "$AWS_REGION" \
    --instance-id "$INSTANCE_ID" \
    --availability-zone "$worker_az" \
    --instance-os-user "$REMOTE_USER" \
    --ssh-public-key "file://$key_file.pub" >/dev/null
  if ssh -q -i "$key_file" -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new \
      -o ConnectTimeout=10 "$REMOTE_USER@$worker_ip" true; then
    break
  fi
  sleep 5
done

printf -v remote_command '%q ' "$@"
ssh -i "$key_file" -o IdentitiesOnly=yes "$REMOTE_USER@$worker_ip" \
  "cd $(printf '%q' "$REMOTE_PROJECT_DIR") && exec ./conda/bin/python $remote_command"
