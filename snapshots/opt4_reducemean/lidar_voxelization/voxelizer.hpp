// Ported from NVIDIA Lidar_AI_Solution CUDA-BEVFusion src/bevfusion/lidar-voxelization.hpp
// SYCL port of the voxelization interface. Algorithm/semantics unchanged.
// SPDX-License-Identifier: MIT (NVIDIA original)

#ifndef __LIDAR_VOXELIZATION_HPP__
#define __LIDAR_VOXELIZATION_HPP__

#include <memory>
#include <vector>

#include "common/dtype.hpp"

namespace bevfusion {
namespace lidar {

enum class CoordinateOrder : int {
  NoneOrder = 0,
  XYZ = 1,  // BEVFusion
  ZYX = 2   // CenterPoint
};

struct VoxelizationParameter {
  nvtype::Float3 min_range;
  nvtype::Float3 max_range;
  nvtype::Float3 voxel_size;
  nvtype::Int3 grid_size;
  int num_feature;
  int max_voxels;
  int max_points_per_voxel;
  int max_points;

  static nvtype::Int3 compute_grid_size(const nvtype::Float3& max_range, const nvtype::Float3& min_range,
                                        const nvtype::Float3& voxel_size);
};

class Voxelization {
 public:
  virtual ~Voxelization() = default;
  // points and voxels must be of half-float device pointer.
  // stream is a sycl::queue* (nullptr => use the implementation's internal queue).
  virtual void forward(const nvtype::half* points, int num_points, void* stream = nullptr,
                       CoordinateOrder output_order = CoordinateOrder::XYZ) = 0;

  virtual unsigned int num_voxels() = 0;
  virtual unsigned int voxel_dim() = 0;
  virtual unsigned int indices_dim() = 0;
  virtual std::vector<int> grid_size() = 0;
  virtual const void* indices() = 0;
  virtual const void* features() = 0;
  virtual CoordinateOrder order() = 0;

  // Returns the implementation's internal sycl::queue* so callers can allocate
  // USM in the SAME context (cast the void* to sycl::queue*).
  virtual void* internal_stream() = 0;

  // Per-kernel device profiling from the most recent forward() call.
  // Returns true if profiling was enabled (queue built with enable_profiling,
  // i.e. VOX_PROFILE env var was set at construction) and a run has completed;
  // the three out-params are filled with each kernel's device execution time in
  // nanoseconds. Returns false otherwise (out-params untouched). The caller must
  // ensure the queue is idle (e.g. q.wait()) before calling.
  virtual bool last_profile(uint64_t& build_hash_ns, uint64_t& voxelization_ns,
                            uint64_t& reduce_mean_ns) = 0;
};

std::shared_ptr<Voxelization> create_voxelization(VoxelizationParameter parameter);

};  // namespace lidar
};  // namespace bevfusion

#endif  // __LIDAR_VOXELIZATION_HPP__
