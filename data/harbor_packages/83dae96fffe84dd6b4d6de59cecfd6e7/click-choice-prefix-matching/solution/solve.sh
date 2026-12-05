#!/usr/bin/env bash
set -euo pipefail

cd /workspace
git apply --whitespace=nowarn /solution/reference.patch
