#!/usr/bin/env bash
set -euo pipefail

BUCKET="${1:?usage: fetch_checkpoint.sh <bucket-name> [object-key]}"
KEY="${2:-checkpoints/vit_B_s42.pt}"
DEST=/opt/pneumovision/checkpoints/vit_B_s42.pt

aws s3 cp "s3://${BUCKET}/${KEY}" "$DEST"
ls -lh "$DEST"
sha256sum "$DEST"
