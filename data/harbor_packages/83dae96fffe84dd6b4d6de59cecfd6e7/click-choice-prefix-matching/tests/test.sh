#!/usr/bin/env bash
set -euo pipefail

mkdir -p /logs/verifier
cd /workspace

# Copy verifier-only functional test file into workspace at verification time
cp /tests/test_orbit_choice_prefix.py /workspace/tests/test_orbit_choice_prefix.py

set +e
PYTHONPATH=/workspace/src pytest -v --tb=short -o cache_dir=/tmp/pytest_cache \
  /workspace/tests/test_orbit_choice_prefix.py tests/test_info_dict.py tests/test_types/test_Choice.py
PYTEST_EXIT=$?
set -e

if [ "$PYTEST_EXIT" -eq 0 ]; then
  echo "1.0" > /logs/verifier/reward.txt
else
  echo "0.0" > /logs/verifier/reward.txt
fi

exit "$PYTEST_EXIT"
