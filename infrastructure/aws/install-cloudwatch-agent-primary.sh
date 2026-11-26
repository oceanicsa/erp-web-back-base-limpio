#!/usr/bin/env bash
# Una vez en oceanicunno (instancia primaria, NO en el ASG).
# Publica mem_used_percent para AlarmScaleOutPrimaryMemory en CloudFormation.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CFG="${SCRIPT_DIR}/cloudwatch-agent-primary-instance.json"

if [ ! -f "$CFG" ]; then
  echo "No encuentro $CFG" >&2
  exit 1
fi

if ! command -v /opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl \
  >/dev/null 2>&1; then
  tmpdeb="$(mktemp)"
  curl -fsSL -o "$tmpdeb" \
    https://s3.amazonaws.com/amazoncloudwatch-agent/ubuntu/amd64/latest/amazon-cloudwatch-agent.deb
  sudo dpkg -i "$tmpdeb"
  rm -f "$tmpdeb"
fi

sudo mkdir -p /opt/aws/amazon-cloudwatch-agent/etc
sudo cp "$CFG" /opt/aws/amazon-cloudwatch-agent/etc/amazon-cloudwatch-agent.json
sudo /opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl \
  -a fetch-config -m ec2 \
  -c file:/opt/aws/amazon-cloudwatch-agent/etc/amazon-cloudwatch-agent.json \
  -s

echo "OK. CloudWatch → CWAgent → mem_used_percent (InstanceId de esta máquina)."
