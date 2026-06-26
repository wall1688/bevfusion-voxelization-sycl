// B-path: same-platform fair comparison — hash-table-SYCL port (ours) vs
// dense-SYCL voxelizer (Intel container's pointpillars::Voxelizer).
//
// Both voxelizers run on the SAME Intel Arc GPU (opencl backend), SAME point
// cloud, SAME params (CenterPoint coarse — the only regime where the dense
// voxelizer's grid-sized scratch buffer fits; at BEVFusion fine params the
// dense buffer would be ~16GB and OOM). The only variable is the algorithm
// implementation: sparse hash-table vs dense-grid-scatter.
//
// Precision note: our port natively consumes half points (BEVFusion native
// input); the dense voxelizer consumes float. Both promote to float for the
// index math, so the compute is comparable; the input buffer read is 2x for
// dense. At 0.8m coarse voxels half precision (ulp ~0.06) is far below the
// voxel size, so both produce the same voxels — the count match is a sanity
// check on fairness.
//
// Usage: ./test_bench_compare <points.bin> [runs=20]
// SPDX-License-Identifier: MIT
#include "lidar_voxelization/voxelizer.hpp"          // our hash-table port
#include "pointpillars/voxelizer.hpp"                 // dense (Intel)
#include "common/voxelizer_utils.hpp"                 // dense dep (div_up)

#include <sycl/sycl.hpp>

#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <vector>

using namespace sycl;
using namespace bevfusion::lidar;

// ---- CenterPoint coarse params (shared by both voxelizers) ----
// grid = 128 x 128 x 1 = 16384 cells. Dense pillar_buffer = 16384*100*5*4B
// = 32MB — fits easily. This is the only regime where dense can run.
static constexpr float CP_XMIN = 0.0f, CP_YMIN = -51.2f, CP_ZMIN = -5.0f;
static constexpr float CP_XMAX = 102.4f, CP_YMAX = 51.2f, CP_ZMAX = 3.0f;
static constexpr float CP_VX = 0.8f, CP_VY = 0.8f, CP_VZ = 8.0f;
static constexpr int CP_MAX_VOXELS = 12000;
static constexpr int CP_MAX_PTS = 100;
static constexpr int CP_DIM = 5;  // our .bin is [N,5]; both read 5 features

static std::vector<float> read_bin(const std::string& path, int& num_points, int dim) {
  std::ifstream f(path, std::ios::binary | std::ios::ate);
  if (!f) throw std::runtime_error("cannot open " + path);
  size_t bytes = f.tellg();
  f.seekg(0);
  size_t per = dim * sizeof(float);
  if (bytes % per != 0) throw std::runtime_error("file size not a multiple of dim*4");
  num_points = (int)(bytes / per);
  std::vector<float> v(num_points * dim);
  f.read(reinterpret_cast<char*>(v.data()), bytes);
  return v;
}

static double now_s() {
  return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

int main(int argc, char** argv) {
  try {
    if (argc < 2) {
      std::cerr << "usage: " << argv[0] << " <points.bin> [runs=20]\n";
      return 1;
    }
    std::string path = argv[1];
    int runs = (argc >= 3) ? std::atoi(argv[2]) : 20;
    int dim = CP_DIM;

    int num_points = 0;
    std::vector<float> host_f = read_bin(path, num_points, dim);
    std::cout << "loaded " << path << ": " << num_points << " points x " << dim << " features\n";
    std::cout << "params: CenterPoint coarse (voxel 0.8/0.8/8.0, grid 128x128x1, max_voxels "
              << CP_MAX_VOXELS << ", max_pts " << CP_MAX_PTS << ")\n\n";

    // ---------- A) our hash-table port (half input) ----------
    {
      std::cout << "===== [A] hash-table-SYCL port (ours) =====\n";
      VoxelizationParameter p;
      p.min_range = {CP_XMIN, CP_YMIN, CP_ZMIN};
      p.max_range = {CP_XMAX, CP_YMAX, CP_ZMAX};
      p.voxel_size = {CP_VX, CP_VY, CP_VZ};
      p.grid_size = VoxelizationParameter::compute_grid_size(p.max_range, p.min_range, p.voxel_size);
      p.num_feature = dim;
      p.max_points_per_voxel = CP_MAX_PTS;
      p.max_points = std::max(num_points, 300000);
      p.max_voxels = CP_MAX_VOXELS;

      auto vox = create_voxelization(p);
      if (!vox) throw std::runtime_error("create_voxelization failed");
      queue& q = *static_cast<queue*>(vox->internal_stream());
      std::cout << "Running on: " << q.get_device().get_info<info::device::name>() << "\n";

      // float -> half
      std::vector<sycl::half> host_h((size_t)num_points * dim);
      for (int i = 0; i < num_points * dim; ++i) host_h[i] = (sycl::half)host_f[i];
      sycl::half* d_pts = malloc_device<sycl::half>(host_h.size(), q);
      q.memcpy(d_pts, host_h.data(), host_h.size() * sizeof(sycl::half)).wait();

      // warmup
      vox->forward((const nvtype::half*)d_pts, num_points, &q, CoordinateOrder::XYZ);
      q.wait();
      int v_ours = (int)vox->num_voxels();

      double best = 1e9, sum = 0;
      for (int r = 0; r < runs; ++r) {
        double t0 = now_s();
        vox->forward((const nvtype::half*)d_pts, num_points, &q, CoordinateOrder::XYZ);
        q.wait();
        double dt = now_s() - t0;
        best = std::min(best, dt);
        sum += dt;
      }
      v_ours = (int)vox->num_voxels();
      double thru = num_points / (best * 1e6);
      std::cout << "[A] voxels=" << v_ours << "  time best=" << best * 1e3 << " ms  avg=" << sum / runs * 1e3
                << " ms  throughput=" << thru << " Mpts/s (" << runs << " runs)\n\n";
      free(d_pts, q);
    }

    // ---------- B) dense-SYCL voxelizer (Intel, float input) ----------
    {
      std::cout << "===== [B] dense-SYCL voxelizer (Intel pointpillars) =====\n";
      queue q{sycl::device{sycl::gpu_selector_v}, sycl::property::queue::in_order{}};
      std::cout << "Running on: " << q.get_device().get_info<info::device::name>() << "\n";

      pointpillars::VoxelizerConfig cfg;
      cfg.pc_range = {CP_XMIN, CP_YMIN, CP_ZMIN, CP_XMAX, CP_YMAX, CP_ZMAX};
      cfg.voxel_size = {CP_VX, CP_VY, CP_VZ};
      cfg.max_num_points_per_voxel = CP_MAX_PTS;
      cfg.max_voxels = CP_MAX_VOXELS;
      cfg.point_dim = dim;

      pointpillars::Voxelizer dense(q, cfg);

      float* d_pts = malloc_device<float>(host_f.size(), q);
      q.memcpy(d_pts, host_f.data(), host_f.size() * sizeof(float)).wait();

      // warmup
      int v_dense = dense.run(d_pts, num_points);
      q.wait_and_throw();

      double best = 1e9, sum = 0;
      for (int r = 0; r < runs; ++r) {
        double t0 = now_s();
        dense.run(d_pts, num_points);
        q.wait_and_throw();
        double dt = now_s() - t0;
        best = std::min(best, dt);
        sum += dt;
      }
      v_dense = dense.num_voxels();
      double thru = num_points / (best * 1e6);
      std::cout << "[B] voxels=" << v_dense << "  time best=" << best * 1e3 << " ms  avg=" << sum / runs * 1e3
                << " ms  throughput=" << thru << " Mpts/s (" << runs << " runs)\n\n";
      free(d_pts, q);
    }

    std::cout << "=== bench_compare done ===\n";
    return 0;
  } catch (sycl::exception& e) {
    std::cerr << "SYCL exception: " << e.what() << "\n";
    return 1;
  } catch (std::exception& e) {
    std::cerr << "Error: " << e.what() << "\n";
    return 1;
  }
}
