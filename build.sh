#!/usr/bin/env bash
# Build script for the SYCL voxelizer port.
# Compiles on the Intel HOST (icpx is in PATH via ~/.bashrc; /opt/intel/setvars
# is only sourced if present, e.g. inside the container — but the container has
# no icpx, so always build on the host).
#
# Directory layout (2026-06-26 reorg): each test purpose has its own subfolder
# under lidar_voxelization/test/, holding BOTH the .cpp source and the compiled
# binary. Point clouds live under lidar_voxelization/test/data/{real,synthetic}/.
# Early oneAPI-learning experiments live under ../test_intel_env/.
set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cd "${SCRIPT_DIR}"

if [ -f /opt/intel/oneapi/setvars.sh ]; then
  # setvars.sh references unbound vars internally, so relax `set -u` around it.
  set +u
  # shellcheck disable=SC1091
  source /opt/intel/oneapi/setvars.sh
  set -u
else
  echo "[build.sh] no /opt/intel/setvars.sh (host build — relying on PATH icpx)"
fi

CXX=${CXX:-icpx}
# NOTE on FP flags: tried -ffp-model=precise -fno-fast-math -fimf-precision=high
# to force correctly-rounded device division — verified they do NOT change the
# voxelization result on the Intel GPU OpenCL backend (the GPU's div instruction
# is reciprocal-approximation based and not IEEE-correctly-rounded regardless of
# compiler flags). Kept precise flags anyway as good practice; the residual
# ~1.6% boundary-voxel shift is an inherent device characteristic, handled by
# the test's ±1-neighbour boundary-shift check, not by these flags.
COMMON_FLAGS=(-fsycl -std=c++17 -O2 -g -I "${SCRIPT_DIR}" \
  -ffp-model=precise -fno-fast-math -fimf-precision=high)
SRC=lidar_voxelization/voxelizer.cpp
TEST=lidar_voxelization/test

echo "[build.sh] using ${CXX}"

# 1. small synthetic correctness test (seq_cst baseline)
"${CXX}" "${COMMON_FLAGS[@]}" "${SRC}" \
  "${TEST}/correctness/test_voxelizer.cpp" \
  -o "${TEST}/correctness/test_voxelizer"
echo "[build.sh] built ${TEST}/correctness/test_voxelizer"

# 2. real point-cloud correctness + performance test (seq_cst baseline)
"${CXX}" "${COMMON_FLAGS[@]}" "${SRC}" \
  "${TEST}/real/test_voxelizer_real.cpp" \
  -o "${TEST}/real/test_voxelizer_real"
echo "[build.sh] built ${TEST}/real/test_voxelizer_real"

# 3. B-path: hash-table-SYCL (ours) vs dense-SYCL (Intel) fair comparison.
# Links our voxelizer.cpp + the extracted dense voxelizer.cpp + the harness.
COMMON_FLAGS_BENCH=("${COMMON_FLAGS[@]}" -I "${SCRIPT_DIR}/lidar_voxelization/dense_ref")
"${CXX}" "${COMMON_FLAGS_BENCH[@]}" \
  "${SRC}" \
  lidar_voxelization/dense_ref/pointpillars/voxelizer.cpp \
  "${TEST}/bench_compare/test_bench_compare.cpp" \
  -o "${TEST}/bench_compare/test_bench_compare"
echo "[build.sh] built ${TEST}/bench_compare/test_bench_compare"

# 4. C-path step 1: per-kernel SYCL event profiling (VOX_PROFILE=1 at runtime, seq_cst)
"${CXX}" "${COMMON_FLAGS[@]}" "${SRC}" \
  "${TEST}/profile/test_voxelizer_profile.cpp" \
  -o "${TEST}/profile/test_voxelizer_profile"
echo "[build.sh] built ${TEST}/profile/test_voxelizer_profile"

# 5-6. C-path optimization: relaxed-atomics variants (compile voxelizer.cpp with
# -DVOX_RELAXED_ATOMICS). Same sources; A/B vs the seq_cst binaries above.
RELAXED_FLAGS=(-DVOX_RELAXED_ATOMICS)
"${CXX}" "${COMMON_FLAGS[@]}" "${RELAXED_FLAGS[@]}" "${SRC}" \
  "${TEST}/profile/test_voxelizer_profile.cpp" \
  -o "${TEST}/profile/test_voxelizer_profile_relaxed"
echo "[build.sh] built ${TEST}/profile/test_voxelizer_profile_relaxed"
"${CXX}" "${COMMON_FLAGS[@]}" "${RELAXED_FLAGS[@]}" "${SRC}" \
  "${TEST}/real/test_voxelizer_real.cpp" \
  -o "${TEST}/real/test_voxelizer_real_relaxed"
echo "[build.sh] built ${TEST}/real/test_voxelizer_real_relaxed"

echo "[build.sh] all 6 targets built."
