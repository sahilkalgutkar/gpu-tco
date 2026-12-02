#!/usr/bin/env bash
# Run the checks against the real inputs, then against copies with one typical mistake each.
# The real inputs must pass, and every broken copy must fail on the check meant to catch it,
# or this script exits non-zero.
set -euo pipefail
cd "$(dirname "$0")/.."

OUT=build/demo
rm -rf "${OUT}"
mkdir -p "${OUT}"

echo "=== the published inputs"
gputco --no-color check --strict
echo

# expect_fail NAME CHECK_ID: copy the inputs to $OUT/NAME, let the caller break them, then
# run the checks and require CHECK_ID to fail.
fresh() {
  rm -rf "${OUT}/$1"
  cp -R inputs "${OUT}/$1"
}

expect_fail() {
  local name=$1 check=$2 status=0
  gputco --no-color --inputs "${OUT}/${name}" check > "${OUT}/${name}.txt" 2>&1 || status=$?
  if [[ "${status}" -eq 0 ]] || ! grep -qxF "fail  ${check}" "${OUT}/${name}.txt"; then
    cat "${OUT}/${name}.txt"
    echo "FAILED: '${name}' should have failed ${check}" >&2
    exit 1
  fi
  grep -A1 -xF "fail  ${check}" "${OUT}/${name}.txt"
  echo
}

# Replace the first line that matches exactly, and stop if there is none (so the demo can't
# pass by breaking nothing).
edit() {
  local file=$1 old=$2 new=$3
  grep -qxF -- "${old}" "${file}" || { echo "demo: '${old}' not found in ${file}" >&2; exit 1; }
  local tmp="${file}.tmp"
  awk -v old="${old}" -v new="${new}" \
    '!done && $0 == old { print new; done = 1; next } { print }' "${file}" > "${tmp}"
  mv "${tmp}" "${file}"
}

echo "=== electricity typed in cents instead of dollars"
fresh cents
edit "${OUT}/cents/global.yaml" "  value: 0.08948333" "  value: 8.948333"
expect_fail cents input.bounds.global.electricity_usd_per_kwh

echo "=== an 8-GPU server entered as 80 GPUs"
fresh gpu-count
edit "${OUT}/gpu-count/systems/hgx-h100.yaml" "  value: 8" "  value: 80"
expect_fail gpu-count input.bounds.hgx-h100.system_price_usd

echo "=== a per-instance rental price read as per-GPU"
fresh per-instance
edit "${OUT}/per-instance/rentals.yaml" "    quoted_per: instance" "    quoted_per: gpu"
expect_fail per-instance rental.bounds.CoreWeave.hgx-h100

echo "=== an input changed for the next release without saying why"
fresh undocumented
edit "${OUT}/undocumented/model.yaml" "version: 2026.12.0" "version: 2026.12.1"
edit "${OUT}/undocumented/global.yaml" "  value: 1.54" "  value: 1.45"
expect_fail undocumented release.undocumented_change.global.pue

echo "=== the same change, with a reason in model.yaml"
edit "${OUT}/undocumented/model.yaml" "changes: []" \
  "changes: [{input: global.pue, reason: \"demo: a newer survey reports 1.45\"}]"
gputco --no-color --inputs "${OUT}/undocumented" check | tail -1
echo

echo "Demo OK: the published inputs pass and every seeded mistake was caught. Copies in ${OUT}/"
