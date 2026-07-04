#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
PROUTE_DIR="$(cd "$PROJECT_DIR/../PROute-Chain" && pwd)"

export PROUTE_DATA_DIR="${PROUTE_DATA_DIR:-$PROJECT_DIR/data/chain}"
export PROUTE_RPC_ADDR="${PROUTE_RPC_ADDR:-127.0.0.1:8881}"

mkdir -p "$PROUTE_DATA_DIR"

(
  cd "$PROUTE_DIR/core"
  cargo build --release
)

BIN="$PROUTE_DIR/core/target/release/proutechain"
if [ -f "$BIN.exe" ]; then
  BIN="$BIN.exe"
fi

echo "PROUTE_DATA_DIR=$PROUTE_DATA_DIR"
echo "PROUTE_RPC_ADDR=$PROUTE_RPC_ADDR"
exec "$BIN"
