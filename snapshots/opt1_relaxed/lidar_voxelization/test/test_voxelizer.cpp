// Test for the SYCL voxelizer port.
// Strategy: small synthetic point cloud (half) -> run SYCL voxelizer -> copy back ->
// compare against an INDEPENDENT naive CPU reference (mean of points per voxel),
// matched by (x,y,z). Keeps points-per-voxel <= max_points_per_voxel so the
// included point set is deterministic.
// SPDX-License-Identifier: MIT

#include "lidar_voxelization/voxelizer.hpp"

#include <sycl/sycl.hpp>

#include <cmath>
#include <cstdint>
#include <iostream>
#include <map>
#include <stdexcept>
#include <tuple>
#include <vector>

using namespace sycl;
using namespace bevfusion::lidar;

static bool close_enough(float a, float b, float tol = 1e-2f) { return std::fabs(a - b) <= tol; }

// Independent CPU reference: mean of all in-range points per voxel.
static std::map<std::tuple<int, int, int>, std::vector<float>> cpu_reference(
    const std::vector<float>& pts, int num_points, int C, const VoxelizationParameter& param) {
  std::map<std::tuple<int, int, int>, std::vector<float>> sum;
  std::map<std::tuple<int, int, int>, int> count;
  for (int p = 0; p < num_points; ++p) {
    float px = pts[p * C + 0], py = pts[p * C + 1], pz = pts[p * C + 2];
    if (px < param.min_range.x || px >= param.max_range.x) continue;
    if (py < param.min_range.y || py >= param.max_range.y) continue;
    if (pz < param.min_range.z || pz >= param.max_range.z) continue;
    int xi = (int)std::floor((px - param.min_range.x) / param.voxel_size.x);
    int yi = (int)std::floor((py - param.min_range.y) / param.voxel_size.y);
    int zi = (int)std::floor((pz - param.min_range.z) / param.voxel_size.z);
    auto key = std::make_tuple(xi, yi, zi);
    if (sum.find(key) == sum.end()) sum[key] = std::vector<float>(C, 0.f);
    for (int c = 0; c < C; ++c) sum[key][c] += pts[p * C + c];
    count[key] += 1;
  }
  std::map<std::tuple<int, int, int>, std::vector<float>> mean;
  for (auto& kv : sum) {
    int n = count[kv.first];
    mean[kv.first].resize(C);
    for (int c = 0; c < C; ++c) mean[kv.first][c] = kv.second[c] / n;
  }
  return mean;
}

int main() {
  try {
    VoxelizationParameter param;
    param.min_range = {0.f, 0.f, 0.f};
    param.max_range = {4.f, 4.f, 4.f};
    param.voxel_size = {1.f, 1.f, 1.f};
    param.grid_size = VoxelizationParameter::compute_grid_size(param.max_range, param.min_range, param.voxel_size);
    param.num_feature = 4;  // x, y, z, intensity
    param.max_voxels = 16;
    param.max_points_per_voxel = 4;
    param.max_points = 64;
    std::cout << "grid=" << param.grid_size.x << "x" << param.grid_size.y << "x" << param.grid_size.z << "\n";

    // 2 points in (0,0,0), 1 in (2,1,0), 1 out of range, 1 in (3,3,3)
    std::vector<float> host_points = {
        0.1f, 0.2f, 0.3f, 1.0f,  // (0,0,0)
        0.5f, 0.5f, 0.5f, 2.0f,  // (0,0,0)
        2.1f, 1.1f, 0.1f, 3.0f,  // (2,1,0)
        10.f, 10.f, 10.f, 4.0f,  // out of range
        3.2f, 3.7f, 3.1f, 5.0f,  // (3,3,3)
    };
    int C = param.num_feature;
    int num_points = (int)host_points.size() / C;

    auto ref = cpu_reference(host_points, num_points, C, param);

    auto vox = create_voxelization(param);
    if (!vox) throw std::runtime_error("create_voxelization failed");

    // Use the voxelizer's internal queue so d_points and the hash table share
    // one SYCL context (USM pointers are not portable across contexts).
    queue& q = *static_cast<queue*>(vox->internal_stream());
    std::cout << "Running on: " << q.get_device().get_info<info::device::name>() << "\n";

    // host -> half -> device
    std::vector<sycl::half> host_half(host_points.size());
    for (size_t i = 0; i < host_points.size(); ++i) host_half[i] = (sycl::half)host_points[i];
    sycl::half* d_points = malloc_device<sycl::half>(host_half.size(), q);
    q.memcpy(d_points, host_half.data(), host_half.size() * sizeof(sycl::half)).wait();

    // ---- XYZ run ----
    vox->forward((const nvtype::half*)d_points, num_points, &q, CoordinateOrder::XYZ);
    q.wait();

    unsigned int V = vox->num_voxels();
    std::cout << "[XYZ] V=" << V << " (expected " << ref.size() << ")\n";

    std::vector<sycl::half> feats(V * C);
    std::vector<uint32_t> idxs(V * 4);
    q.memcpy(feats.data(), vox->features(), (size_t)V * C * sizeof(sycl::half)).wait();
    q.memcpy(idxs.data(), vox->indices(), (size_t)V * 4 * sizeof(uint32_t)).wait();

    bool ok = (V == ref.size());
    int checked = 0;
    for (unsigned int v = 0; v < V; ++v) {
      int x = (int)idxs[v * 4 + 1];
      int y = (int)idxs[v * 4 + 2];
      int z = (int)idxs[v * 4 + 3];
      auto key = std::make_tuple(x, y, z);
      if (ref.find(key) == ref.end()) {
        std::cerr << "  [FAIL] GPU voxel (" << x << "," << y << "," << z << ") not in reference\n";
        ok = false;
        continue;
      }
      for (int c = 0; c < C; ++c) {
        float g = (float)feats[v * C + c];
        float r = ref[key][c];
        if (!close_enough(g, r)) {
          std::cerr << "  [FAIL] voxel (" << x << "," << y << "," << z << ") feat " << c << " gpu=" << g
                    << " ref=" << r << "\n";
          ok = false;
        }
      }
      ++checked;
    }
    std::cout << "[XYZ] checked " << checked << " voxels against reference\n";

    // ---- ZYX run (verify coordinate order swap) ----
    vox->forward((const nvtype::half*)d_points, num_points, &q, CoordinateOrder::ZYX);
    q.wait();
    V = vox->num_voxels();
    q.memcpy(idxs.data(), vox->indices(), (size_t)V * 4 * sizeof(uint32_t)).wait();
    bool zyx_ok = true;
    for (unsigned int v = 0; v < V; ++v) {
      // ZYX layout: (0, z, y, x)
      int z = (int)idxs[v * 4 + 1];
      int y = (int)idxs[v * 4 + 2];
      int x = (int)idxs[v * 4 + 3];
      auto key = std::make_tuple(x, y, z);
      if (ref.find(key) == ref.end()) {
        std::cerr << "  [FAIL ZYX] voxel (" << x << "," << y << "," << z << ") not in reference\n";
        zyx_ok = false;
      }
    }
    std::cout << "[ZYX] coord-order check " << (zyx_ok ? "passed" : "failed") << "\n";
    ok = ok && zyx_ok;

    free(d_points, q);

    std::cout << (ok ? "=== ALL TESTS PASSED ===" : "=== TESTS FAILED ===") << "\n";
    return ok ? 0 : 1;
  } catch (sycl::exception& e) {
    std::cerr << "SYCL exception: " << e.what() << "\n";
    return 1;
  } catch (std::exception& e) {
    std::cerr << "Error: " << e.what() << "\n";
    return 1;
  }
}
