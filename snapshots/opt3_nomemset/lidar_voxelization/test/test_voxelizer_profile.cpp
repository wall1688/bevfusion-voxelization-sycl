// C-path step 1: per-kernel device profiling of the hash-table SYCL port.
//
// Runs the voxelizer with REAL BEVFusion fine params on a point cloud and uses
// SYCL event profiling to break down the device time of the three kernels:
//   build_hash_table  ->  voxelization<order>  ->  reduce_mean
// plus the host-visible wall time (which also covers the memsets + D2H memcpy
// of the voxel counter). The gap between kernel-sum and wall time is launch /
// memset / memcpy overhead — the first thing to look at after this.
//
// Profiling is opt-in: set VOX_PROFILE=1 (or just run with it set) so the
// internal queue is built with enable_profiling. The test also calls setenv()
// itself before creating the voxelizer, so it is self-contained.
//
// Usage: VOX_PROFILE=1 ./test_voxelizer_profile <points.bin> [runs=20] [XYZ|ZYX]
// SPDX-License-Identifier: MIT
#include "lidar_voxelization/voxelizer.hpp"

#include <sycl/sycl.hpp>

#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <vector>

using namespace sycl;
using namespace bevfusion::lidar;

// Real BEVFusion PointPillars lidar voxelization params (same as test_voxelizer_real).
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

static double now_s() {
  return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

int main(int argc, char** argv) {
  try {
    if (argc < 2) {
      std::cerr << "usage: " << argv[0] << " <points.bin> [runs=20] [XYZ|ZYX]\n";
      return 1;
    }
    std::string path = argv[1];
    int runs = (argc >= 3) ? std::atoi(argv[2]) : 20;
    std::string order_s = (argc >= 4) ? argv[3] : "XYZ";
    CoordinateOrder ord = (order_s == "ZYX") ? CoordinateOrder::ZYX : CoordinateOrder::XYZ;

    // Enable profiling on the internal queue (must be set before construction).
    setenv("VOX_PROFILE", "1", 1);

    VoxelizationParameter p = real_params();
    int feat = p.num_feature;
    int num_points = 0;
    std::vector<float> host_f = read_bin(path, num_points, feat);
    std::cout << "loaded " << path << ": " << num_points << " points x " << feat << " features\n";
    std::cout << "grid=" << p.grid_size.x << "x" << p.grid_size.y << "x" << p.grid_size.z
              << "  order=" << order_s << "  runs=" << runs << "\n";

    if (num_points > p.max_points) {
      std::cout << "[warn] num_points " << num_points << " > max_points " << p.max_points << ", truncating\n";
      num_points = p.max_points;
    }

    std::vector<sycl::half> host_half((size_t)num_points * feat);
    for (int i = 0; i < num_points * feat; ++i) host_half[i] = (sycl::half)host_f[i];

    auto vox = create_voxelization(p);
    if (!vox) throw std::runtime_error("create_voxelization failed");
    queue& q = *static_cast<queue*>(vox->internal_stream());
    std::cout << "Running on: " << q.get_device().get_info<info::device::name>() << "\n";

    sycl::half* d_points = malloc_device<sycl::half>(host_half.size(), q);
    q.memcpy(d_points, host_half.data(), host_half.size() * sizeof(sycl::half)).wait();

    // warmup (not counted)
    vox->forward((const nvtype::half*)d_points, num_points, &q, ord);
    q.wait();

    uint64_t best_build = UINT64_MAX, best_vox = UINT64_MAX, best_reduce = UINT64_MAX;
    double best_wall = 1e9;
    double sum_build = 0, sum_vox = 0, sum_reduce = 0, sum_wall = 0;
    for (int r = 0; r < runs; ++r) {
      double t0 = now_s();
      vox->forward((const nvtype::half*)d_points, num_points, &q, ord);
      q.wait();
      double wall = now_s() - t0;

      uint64_t b = 0, v = 0, rd = 0;
      if (!vox->last_profile(b, v, rd)) {
        std::cerr << "profiling not enabled — set VOX_PROFILE=1\n";
        return 1;
      }
      best_build = std::min(best_build, b);
      best_vox = std::min(best_vox, v);
      best_reduce = std::min(best_reduce, rd);
      best_wall = std::min(best_wall, wall);
      sum_build += b; sum_vox += v; sum_reduce += rd; sum_wall += wall;
    }

    int nv = (int)vox->num_voxels();
    auto ms = [](double ns) { return ns / 1e6; };
    uint64_t best_ksum = best_build + best_vox + best_reduce;
    double avg_ksum = (sum_build + sum_vox + sum_reduce) / runs;

    std::cout << "\n===== per-kernel profiling (device time) =====\n";
    std::cout << "voxels produced: " << nv << "\n\n";
    std::cout << "                       best (ms)   avg (ms)   share(best)\n";
    std::cout << "  build_hash_table : " << ms(best_build) << "       " << ms(sum_build / runs)
              << "       " << (100.0 * best_build / best_ksum) << "%\n";
    std::cout << "  voxelization     : " << ms(best_vox) << "       " << ms(sum_vox / runs)
              << "       " << (100.0 * best_vox / best_ksum) << "%\n";
    std::cout << "  reduce_mean      : " << ms(best_reduce) << "       " << ms(sum_reduce / runs)
              << "       " << (100.0 * best_reduce / best_ksum) << "%\n";
    std::cout << "  -------------------------------------------\n";
    std::cout << "  kernel sum       : " << ms(best_ksum) << "       " << ms(avg_ksum) << "\n";
    std::cout << "  wall (host)      : " << best_wall * 1e3 << "       " << (sum_wall / runs) * 1e3 << "\n";
    std::cout << "  overhead (wall-ksum, best): " << (best_wall * 1e3 - ms(best_ksum)) << " ms  ("
              << (100.0 * (best_wall * 1e3 - ms(best_ksum)) / (best_wall * 1e3)) << "% of wall)\n";
    std::cout << "  throughput (kernel sum): " << (num_points / (ms(best_ksum) * 1e-3 * 1e6)) << " Mpts/s\n";

    free(d_points, q);
    std::cout << "\n=== profile done ===\n";
    return 0;
  } catch (sycl::exception& e) {
    std::cerr << "SYCL exception: " << e.what() << "\n";
    return 1;
  } catch (std::exception& e) {
    std::cerr << "Error: " << e.what() << "\n";
    return 1;
  }
}
