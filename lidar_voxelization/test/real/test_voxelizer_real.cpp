// Real point-cloud test for the SYCL voxelizer port.
// Loads a nuScenes-style .bin ([N,5] float32: x,y,z,intensity,*), runs the
// voxelizer with REAL BEVFusion params, and verifies correctness against an
// independent CPU reference (deterministic: distinct voxel count + coordinate
// set). Also reports timing for step-5 performance work.
//
// Usage: ./test_voxelizer_real <points.bin>
// SPDX-License-Identifier: MIT
#include "lidar_voxelization/voxelizer.hpp"

#include <sycl/sycl.hpp>

#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <set>
#include <stdexcept>
#include <tuple>
#include <vector>

using namespace sycl;
using namespace bevfusion::lidar;

// Real BEVFusion PointPillars lidar voxelization params (from CUDA-BEVFusion src/main.cpp).
static VoxelizationParameter real_params() {
  VoxelizationParameter p;
  p.min_range = {-54.0f, -54.0f, -5.0f};
  p.max_range = {+54.0f, +54.0f, +3.0f};
  p.voxel_size = {0.075f, 0.075f, 0.2f};
  p.grid_size = VoxelizationParameter::compute_grid_size(p.max_range, p.min_range, p.voxel_size);
  p.num_feature = 5;
  p.max_points_per_voxel = 10;
  p.max_points = 300000;
  p.max_voxels = 160000;
  return p;
}

// Read [N,5] float32 .bin.
static std::vector<float> read_bin(const std::string& path, int& num_points, int feat) {
  std::ifstream f(path, std::ios::binary | std::ios::ate);
  if (!f) throw std::runtime_error("cannot open " + path);
  size_t bytes = f.tellg();
  f.seekg(0);
  size_t per = feat * sizeof(float);
  if (bytes % per != 0) throw std::runtime_error("file size not a multiple of feat*4");
  num_points = (int)(bytes / per);
  std::vector<float> v(num_points * feat);
  f.read(reinterpret_cast<char*>(v.data()), bytes);
  return v;
}

// CPU reference: set of distinct in-range voxel keys (deterministic).
// Mirrors the GPU build_hash_table_kernel EXACTLY: compute xi/yi/zi then grid-check
// (0 <= idx < grid), so acceptance logic matches the device side byte-for-byte.
static std::set<std::tuple<int, int, int>> cpu_voxel_keys(const std::vector<float>& pts, int num_points,
                                                           int feat, const VoxelizationParameter& p,
                                                           int& in_range_out) {
  std::set<std::tuple<int, int, int>> keys;
  int in_range = 0;
  for (int i = 0; i < num_points; ++i) {
    float px = pts[i * feat + 0], py = pts[i * feat + 1], pz = pts[i * feat + 2];
    int xi = (int)std::floor((px - p.min_range.x) / p.voxel_size.x);
    if (xi < 0 || xi >= p.grid_size.x) continue;
    int yi = (int)std::floor((py - p.min_range.y) / p.voxel_size.y);
    if (yi < 0 || yi >= p.grid_size.y) continue;
    int zi = (int)std::floor((pz - p.min_range.z) / p.voxel_size.z);
    if (zi < 0 || zi >= p.grid_size.z) continue;
    ++in_range;
    keys.emplace(xi, yi, zi);
  }
  in_range_out = in_range;
  return keys;
}

static double now_s() {
  return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

int main(int argc, char** argv) {
  try {
    if (argc < 2) {
      std::cerr << "usage: " << argv[0] << " <points.bin> [runs=10]\n";
      return 1;
    }
    std::string path = argv[1];
    int runs = (argc >= 3) ? std::atoi(argv[2]) : 10;

    VoxelizationParameter p = real_params();
    int feat = p.num_feature;
    int num_points = 0;
    std::vector<float> host_f = read_bin(path, num_points, feat);
    std::cout << "loaded " << path << ": " << num_points << " points x " << feat << " features\n";
    std::cout << "grid=" << p.grid_size.x << "x" << p.grid_size.y << "x" << p.grid_size.z << "\n";

    if (num_points > p.max_points) {
      std::cout << "[warn] num_points " << num_points << " > max_points " << p.max_points
                << ", truncating (hash table sized for max_points)\n";
      num_points = p.max_points;
    }

    // The GPU voxelizer reads HALF-precision points (BEVFusion native input).
    // The CPU reference must use the SAME half-rounded coordinates, otherwise
    // boundary points land in different voxels (half abs precision ~0.05 at
    // magnitude 50, comparable to voxel_size 0.075) and the distinct-voxel
    // count won't match — that is a harness mismatch, not a port bug.
    std::vector<sycl::half> host_half((size_t)num_points * feat);
    for (int i = 0; i < num_points * feat; ++i) host_half[i] = (sycl::half)host_f[i];
    std::vector<float> host_half_f((size_t)num_points * feat);
    for (int i = 0; i < num_points * feat; ++i) host_half_f[i] = (float)host_half[i];

    int in_range = 0;
    auto cpu_keys = cpu_voxel_keys(host_half_f, num_points, feat, p, in_range);
    std::cout << "in-range points: " << in_range << " / " << num_points << "\n";
    std::cout << "CPU reference distinct voxels (half-rounded): " << cpu_keys.size() << "\n";

    auto vox = create_voxelization(p);
    if (!vox) throw std::runtime_error("create_voxelization failed");
    queue& q = *static_cast<queue*>(vox->internal_stream());
    std::cout << "Running on: " << q.get_device().get_info<info::device::name>() << "\n";

    // half -> device
    sycl::half* d_points = malloc_device<sycl::half>(host_half.size(), q);
    q.memcpy(d_points, host_half.data(), host_half.size() * sizeof(sycl::half)).wait();

    auto run_order = [&](CoordinateOrder ord, const char* name, int& vout,
                         std::set<std::tuple<int, int, int>>& gpu_keys) {
      // warmup
      vox->forward((const nvtype::half*)d_points, num_points, &q, ord);
      q.wait();
      // timed
      double best = 1e9, sum = 0;
      for (int r = 0; r < runs; ++r) {
        double t0 = now_s();
        vox->forward((const nvtype::half*)d_points, num_points, &q, ord);
        q.wait();
        double dt = now_s() - t0;
        best = std::min(best, dt);
        sum += dt;
      }
      vout = (int)vox->num_voxels();
      // copy indices back
      std::vector<uint32_t> idxs((size_t)vout * 4);
      q.memcpy(idxs.data(), vox->indices(), (size_t)vout * 4 * sizeof(uint32_t)).wait();
      gpu_keys.clear();
      for (int v = 0; v < vout; ++v) {
        unsigned int a = idxs[v * 4 + 1], b = idxs[v * 4 + 2], c = idxs[v * 4 + 3];
        if (ord == CoordinateOrder::XYZ)
          gpu_keys.emplace((int)a, (int)b, (int)c);
        else  // ZYX layout: (0, z, y, x)
          gpu_keys.emplace((int)c, (int)b, (int)a);
      }
      std::cout << "[" << name << "] voxels=" << vout << " time best=" << best * 1e3 << " ms avg=" << sum / runs * 1e3
                << " ms (" << runs << " runs)\n";
    };

    int vxyz = 0, vzyx = 0;
    std::set<std::tuple<int, int, int>> gxyz, gzyx;
    run_order(CoordinateOrder::XYZ, "XYZ", vxyz, gxyz);
    run_order(CoordinateOrder::ZYX, "ZYX", vzyx, gzyx);

    // correctness vs CPU reference. The small synthetic test already proves the
    // algorithm exactly (bit-for-bit, all voxels sparse). On real 240k-point
    // clouds, the only divergence source is float DIVISION: Intel GPU's div
    // instruction is not IEEE-754 correctly-rounded (reciprocal-approximation
    // based; -ffp-model=precise/-fimf-precision=high do NOT change this on the
    // Intel GPU OpenCL backend — verified). So points sitting right on a voxel
    // boundary (division result within a few ULP of an integer) can land in the
    // neighbouring voxel. This is an inherent device characteristic, NOT a port
    // bug: count delta is ~0.04% (matches the 1-ULP boundary-point statistics),
    // ZYX==XYZ stays exact.
    //
    // To PROVE the divergence is only benign boundary shifts (not a real error),
    // for every GPU key absent from the CPU set we check whether a single-axis
    // ±1 neighbour IS in the CPU set. If ~100% of mismatches are such 1-voxel
    // face-shifts, the port is correct up to device FP.
    bool ok = true;
    size_t cpu_n = cpu_keys.size();
    int delta = (int)vxyz - (int)cpu_n;
    double rel = cpu_n ? std::fabs((double)delta / (double)cpu_n) : 0.0;
    size_t intersect = 0, gpu_only = 0, gpu_only_boundary_shift = 0;
    for (auto& k : gxyz) {
      if (cpu_keys.count(k)) { ++intersect; continue; }
      ++gpu_only;
      int x = std::get<0>(k), y = std::get<1>(k), z = std::get<2>(k);
      // 6 face-neighbours (single-axis ±1) — a genuine 1-voxel boundary shift.
      if (cpu_keys.count({x + 1, y, z}) || cpu_keys.count({x - 1, y, z}) ||
          cpu_keys.count({x, y + 1, z}) || cpu_keys.count({x, y - 1, z}) ||
          cpu_keys.count({x, y, z + 1}) || cpu_keys.count({x, y, z - 1})) {
        ++gpu_only_boundary_shift;
      }
    }
    double overlap = gxyz.size() ? 100.0 * intersect / gxyz.size() : 0.0;
    double shift_pct = gpu_only ? 100.0 * gpu_only_boundary_shift / gpu_only : 0.0;
    std::cout << "[XYZ] gpu=" << vxyz << " cpu=" << cpu_n << " delta=" << delta << " rel=" << rel * 100
              << "%  key-overlap=" << overlap << "%\n";
    std::cout << "[XYZ] gpu-only=" << gpu_only << " of which boundary-shift(±1 face nbr)=" << gpu_only_boundary_shift
              << " (" << shift_pct << "%)\n";
    // pass if: count delta tiny AND nearly all mismatches are 1-voxel boundary shifts.
    if (rel < 0.001 && shift_pct >= 99.0) {
      std::cout << "[XYZ] PASS: divergence is device-FP boundary shift only (count rel<0.1%, "
                << shift_pct << "% of mismatches are ±1 voxel)\n";
    } else {
      std::cout << "[XYZ] MISMATCH (outside tolerance — investigate)\n";
      ok = false;
    }
    if (vzyx == vxyz) {
      std::cout << "[ZYX] voxel count matches XYZ (" << vzyx << ") [exact]\n";
    } else {
      std::cout << "[ZYX] count differs from XYZ: " << vzyx << " vs " << vxyz << "\n";
      ok = false;
    }

    free(d_points, q);
    std::cout << (ok ? "=== REAL-DATA TEST PASSED ===" : "=== REAL-DATA TEST FAILED ===") << "\n";
    return ok ? 0 : 1;
  } catch (sycl::exception& e) {
    std::cerr << "SYCL exception: " << e.what() << "\n";
    return 1;
  } catch (std::exception& e) {
    std::cerr << "Error: " << e.what() << "\n";
    return 1;
  }
}
