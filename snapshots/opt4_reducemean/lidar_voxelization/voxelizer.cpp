// Ported from NVIDIA Lidar_AI_Solution CUDA-BEVFusion src/bevfusion/lidar-voxelization.cu
// SYCL port. Algorithm preserved 1:1 (hash table + scatter + reduce_mean, half, XYZ/ZYX).
// SPDX-License-Identifier: MIT (NVIDIA original)

#include "lidar_voxelization/voxelizer.hpp"
#include "common/launch.hpp"
#include "common/check.hpp"

#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <sycl/sycl.hpp>

namespace bevfusion {
namespace lidar {

// --------------------------------------------------------------------------- //
// device-side helpers (compiled for device when called from parallel_for)
// --------------------------------------------------------------------------- //

static inline uint64_t hash(uint64_t k) {
  k ^= k >> 16;
  k *= 0x85ebca6b;
  k ^= k >> 13;
  k *= 0xc2b2ae35;
  k ^= k >> 16;
  return k;
}

static inline void insert_to_hash_table(const uint32_t key, uint32_t* value, const uint32_t hash_size,
                                        uint32_t* hash_table) {
  uint64_t hash_value = hash(key);
  uint32_t slot = hash_value % (hash_size / 2);  // key, value
  uint32_t empty_key = UINT32_MAX;
  while (true) {
    // CUDA: pre_key = atomicCAS(hash_table + slot, empty_key, key);
    uint32_t pre_key = nv::atomic_cas(hash_table + slot, empty_key, key);
    if (pre_key == empty_key) {
      uint32_t vid = nv::atomic_fetch_add<uint32_t>(value, 1u);
      nv::atomic_store(hash_table + slot + hash_size / 2, vid);
      break;
    } else if (pre_key == key) {
      break;
    }
    slot = (slot + 1) % (hash_size / 2);
  }
}

static inline uint32_t lookup_hash_table(const uint32_t key, const uint32_t hash_size, uint32_t* hash_table) {
  uint64_t hash_value = hash(key);
  uint32_t slot = hash_value % (hash_size / 2);  // key, value
  uint32_t empty_key = UINT32_MAX;
  while (true /* need to be adjusted according to data*/) {
    uint32_t k = nv::atomic_load(hash_table + slot);
    if (k == key) {
      return nv::atomic_load(hash_table + slot + hash_size / 2);
    } else if (k == empty_key) {
      return empty_key;
    } else {
      slot = (slot + 1) % (hash_size / 2);
    }
  }
  return empty_key;
}

template <CoordinateOrder order>
static inline void save_result_by_order(sycl::uint4* output, unsigned int x, unsigned int y, unsigned int z);

template <>
inline void save_result_by_order<CoordinateOrder::XYZ>(sycl::uint4* output, unsigned int x, unsigned int y,
                                                       unsigned int z) {
  *output = sycl::uint4{0, x, y, z};
}

template <>
inline void save_result_by_order<CoordinateOrder::ZYX>(sycl::uint4* output, unsigned int x, unsigned int y,
                                                       unsigned int z) {
  *output = sycl::uint4{0, z, y, x};
}

// --------------------------------------------------------------------------- //
// kernels (each takes the global 1D index; bounds-checks itself)
// --------------------------------------------------------------------------- //

static inline void build_hash_table_kernel(size_t point_idx, size_t points_size, const sycl::half* points,
                                           VoxelizationParameter param, uint32_t* hash_table,
                                           uint32_t* real_voxel_num) {
  if (point_idx >= points_size) return;

  float px = (float)points[param.num_feature * point_idx + 0];
  float py = (float)points[param.num_feature * point_idx + 1];
  float pz = (float)points[param.num_feature * point_idx + 2];

  int voxel_idx = (int)sycl::floor((px - param.min_range.x) / param.voxel_size.x);
  if (voxel_idx < 0 || voxel_idx >= param.grid_size.x) return;

  int voxel_idy = (int)sycl::floor((py - param.min_range.y) / param.voxel_size.y);
  if (voxel_idy < 0 || voxel_idy >= param.grid_size.y) return;

  int voxel_idz = (int)sycl::floor((pz - param.min_range.z) / param.voxel_size.z);
  if (voxel_idz < 0 || voxel_idz >= param.grid_size.z) return;

  uint32_t voxel_offset = (voxel_idz * param.grid_size.y + voxel_idy) * param.grid_size.x + voxel_idx;
  insert_to_hash_table(voxel_offset, real_voxel_num, (uint32_t)(points_size * 2 * 2), hash_table);
}

template <CoordinateOrder order>
static inline void voxelization_kernel(size_t point_idx, size_t points_size, const sycl::half* points,
                                       VoxelizationParameter param, uint32_t* hash_table,
                                       uint32_t* num_points_per_voxel, float* voxels_temp,
                                       uint32_t* voxel_indices) {
  if (point_idx >= points_size) return;

  float px = (float)points[param.num_feature * point_idx + 0];
  float py = (float)points[param.num_feature * point_idx + 1];
  float pz = (float)points[param.num_feature * point_idx + 2];

  if (px < param.min_range.x || px >= param.max_range.x || py < param.min_range.y || py >= param.max_range.y ||
      pz < param.min_range.z || pz >= param.max_range.z) {
    return;
  }

  int voxel_idx = (int)sycl::floor((px - param.min_range.x) / param.voxel_size.x);
  int voxel_idy = (int)sycl::floor((py - param.min_range.y) / param.voxel_size.y);
  int voxel_idz = (int)sycl::floor((pz - param.min_range.z) / param.voxel_size.z);
  if (voxel_idx < 0 || voxel_idx >= param.grid_size.x) return;
  if (voxel_idy < 0 || voxel_idy >= param.grid_size.y) return;
  if (voxel_idz < 0 || voxel_idz >= param.grid_size.z) return;

  uint32_t voxel_offset = (voxel_idz * param.grid_size.y + voxel_idy) * param.grid_size.x + voxel_idx;

  uint32_t voxel_id = lookup_hash_table(voxel_offset, (uint32_t)(points_size * 2 * 2), hash_table);
  if (voxel_id >= (uint32_t)param.max_voxels) {
    return;
  }

  uint32_t current_num = nv::atomic_fetch_add<uint32_t>(num_points_per_voxel + voxel_id, 1u);
  if (current_num < (uint32_t)param.max_points_per_voxel) {
    uint32_t dst_offset =
        voxel_id * (param.num_feature * param.max_points_per_voxel) + current_num * param.num_feature;
    uint32_t src_offset = (uint32_t)point_idx * param.num_feature;
    for (int feature_idx = 0; feature_idx < param.num_feature; ++feature_idx) {
      voxels_temp[dst_offset + feature_idx] = (float)points[src_offset + feature_idx];
    }
    // Multiple points in the same voxel write the identical (x,y,z) — idempotent.
    save_result_by_order<order>((sycl::uint4*)voxel_indices + voxel_id, (unsigned int)voxel_idx,
                                (unsigned int)voxel_idy, (unsigned int)voxel_idz);
  }
}

static inline void reduce_mean_kernel(size_t voxel_idx, size_t num_voxels, float* voxels_temp,
                                      uint32_t* num_points_per_voxel, int max_points_per_voxel, int feature_num,
                                      sycl::half* voxel_features) {
  if (voxel_idx >= num_voxels) return;

  num_points_per_voxel[voxel_idx] = num_points_per_voxel[voxel_idx] > (uint32_t)max_points_per_voxel
                                        ? (uint32_t)max_points_per_voxel
                                        : num_points_per_voxel[voxel_idx];
  int valid_points_num = (int)num_points_per_voxel[voxel_idx];
  // opt2: reduce_mean is launched over max_voxels (not the host-known real count)
  // to avoid a mid-pipeline host sync, so slots beyond the real voxel count have
  // num_points == 0 (memset) and voxels_temp == 0xff — skip them (would div-by-0).
  if (valid_points_num <= 0) return;
  int offset = voxel_idx * max_points_per_voxel * feature_num;
  // opt4: accumulate in registers with a single sequential pass over the valid
  // points (point-major layout → consecutive addresses), then one write of the
  // mean per feature. The original loop did a global read-modify-write on
  // voxels_temp[offset+f] every (feature,point) iteration; this avoids those
  // intermediate global writes and reads the point data sequentially.
  // (feature_num is small for lidar — BEVFusion/CenterPoint use 5; cap 16.)
  float acc[16] = {0.f};
  const int feat = feature_num;
  for (int p = 0; p < valid_points_num; ++p) {
    const float* pt = voxels_temp + offset + p * feat;
    for (int f = 0; f < feat; ++f) acc[f] += pt[f];
  }
  sycl::half* out = voxel_features + voxel_idx * feat;
  const float inv = 1.0f / (float)valid_points_num;
  for (int f = 0; f < feat; ++f) out[f] = (sycl::half)(acc[f] * inv);
}

// --------------------------------------------------------------------------- //
// VoxelizationParameter::compute_grid_size
// --------------------------------------------------------------------------- //

nvtype::Int3 VoxelizationParameter::compute_grid_size(const nvtype::Float3& max_range, const nvtype::Float3& min_range,
                                                      const nvtype::Float3& voxel_size) {
  nvtype::Int3 size;
  size.x = static_cast<int>(std::round((max_range.x - min_range.x) / voxel_size.x));
  size.y = static_cast<int>(std::round((max_range.y - min_range.y) / voxel_size.y));
  size.z = static_cast<int>(std::round((max_range.z - min_range.z) / voxel_size.z));
  return size;
}

// --------------------------------------------------------------------------- //
// VoxelizationImplement
// --------------------------------------------------------------------------- //

// Build the internal GPU queue. Profiling is opt-in via the VOX_PROFILE env
// var: when set, enable_profiling is added so last_profile() can report per-
// kernel device time. When unset the queue is plain (no profiling overhead) —
// this keeps the B-path bench binary fair when profiling isn't requested.
static sycl::queue make_internal_queue() {
  sycl::device dev{sycl::gpu_selector_v};
  if (std::getenv("VOX_PROFILE")) {
    return sycl::queue{dev, sycl::property_list{sycl::property::queue::in_order{},
                                                 sycl::property::queue::enable_profiling{}}};
  }
  return sycl::queue{dev, sycl::property::queue::in_order{}};
}

class VoxelizationImplement : public Voxelization {
 public:
  VoxelizationImplement() {}
  virtual ~VoxelizationImplement() { free_all(); }

  bool init(VoxelizationParameter param) {
    this->param_ = param;
    this->profiling_enabled_ = (std::getenv("VOX_PROFILE") != nullptr);
    this->output_grid_size_ = {(int)param_.grid_size.x, (int)param_.grid_size.y, (int)param_.grid_size.z + 1};

    this->hash_table_size_ = param_.max_points * 2 * 2 * sizeof(unsigned int);
    this->voxels_temp_size_ = param_.max_voxels * param_.max_points_per_voxel * param_.num_feature * sizeof(float);
    this->voxel_features_size_ =
        param_.max_voxels * param_.max_points_per_voxel * param_.num_feature * sizeof(sycl::half);
    this->voxel_num_size_ = param_.max_voxels * sizeof(unsigned int);
    this->voxel_idxs_size_ = param_.max_voxels * 4 * sizeof(unsigned int);

    hash_table_ = (uint32_t*)sycl::malloc_device(hash_table_size_, queue_);
    voxels_temp_ = (float*)sycl::malloc_device(voxels_temp_size_, queue_);
    d_voxel_features_ = (sycl::half*)sycl::malloc_device(voxel_features_size_, queue_);
    d_voxel_num_ = (uint32_t*)sycl::malloc_device(voxel_num_size_, queue_);
    d_voxel_indices_ = (uint32_t*)sycl::malloc_device(voxel_idxs_size_, queue_);
    d_real_num_voxels_ = (uint32_t*)sycl::malloc_device(sizeof(unsigned int), queue_);
    h_real_num_voxels_ = (uint32_t*)sycl::malloc_host(sizeof(unsigned int), queue_);
    if (h_real_num_voxels_) *h_real_num_voxels_ = 0;  // sane before first forward

    if (!hash_table_ || !voxels_temp_ || !d_voxel_features_ || !d_voxel_num_ || !d_voxel_indices_ ||
        !d_real_num_voxels_ || !h_real_num_voxels_) {
      std::cerr << "[VoxelizationImplement] device/host allocation failed\n";
      return false;
    }
    return true;
  }

  void free_all() {
    auto rel = [&](void* p) {
      if (p) sycl::free(p, queue_);
    };
    rel(hash_table_);
    rel(voxels_temp_);
    rel(d_voxel_features_);
    rel(d_voxel_num_);
    rel(d_voxel_indices_);
    rel(d_real_num_voxels_);
    rel(h_real_num_voxels_);
    hash_table_ = nullptr;
    voxels_temp_ = nullptr;
    d_real_num_voxels_ = nullptr;
    d_voxel_num_ = nullptr;
    d_voxel_indices_ = nullptr;
    d_voxel_features_ = nullptr;
    h_real_num_voxels_ = nullptr;
  }

  // points and voxels must be of half type
  virtual void forward(const nvtype::half* points, int num_points, void* stream,
                       CoordinateOrder output_order) override {
    sycl::queue& q = stream ? *static_cast<sycl::queue*>(stream) : queue_;
    const sycl::half* _points = reinterpret_cast<const sycl::half*>(points);

    q.memset(hash_table_, 0xff, hash_table_size_);
    // opt3: dropped the voxels_temp_ 0xff memset (32MB). reduce_mean only reads
    // the [0, valid) point slots of valid voxels, and every one of those slots is
    // written by voxelization this frame (the first max_pts points have
    // current_num < max_pts and always write). Stale inter-frame data in unread
    // slots is never observed. hash_table 0xff (empty_key) and the two 0 memsets
    // (counters) are still required.
    q.memset(d_voxel_num_, 0, voxel_num_size_);
    q.memset(d_real_num_voxels_, 0, sizeof(unsigned int));

    size_t points_size = (size_t)num_points;

    // SYCL device lambdas cannot implicitly capture `this`; copy members by value.
    auto param = param_;
    uint32_t* hash_table = hash_table_;
    uint32_t* d_real_num_voxels = d_real_num_voxels_;
    uint32_t* d_voxel_num = d_voxel_num_;
    float* voxels_temp = voxels_temp_;
    uint32_t* d_voxel_indices = d_voxel_indices_;
    sycl::half* d_voxel_features = d_voxel_features_;

    ev_build_ = nv::linear_launch(q, points_size, [=](size_t idx) {
      build_hash_table_kernel(idx, points_size, _points, param, hash_table, d_real_num_voxels);
    });

    // D2H of real voxel count (async, ordered after build_hash_table in in-order queue)
    q.memcpy(h_real_num_voxels_, d_real_num_voxels_, sizeof(int));

    if (output_order == CoordinateOrder::XYZ) {
      ev_vox_ = nv::linear_launch(q, points_size, [=](size_t idx) {
        voxelization_kernel<CoordinateOrder::XYZ>(idx, points_size, _points, param, hash_table, d_voxel_num,
                                                   voxels_temp, d_voxel_indices);
      });
      this->output_grid_size_ = {(int)param_.grid_size.x, (int)param_.grid_size.y, (int)param_.grid_size.z + 1};
    } else if (output_order == CoordinateOrder::ZYX) {
      ev_vox_ = nv::linear_launch(q, points_size, [=](size_t idx) {
        voxelization_kernel<CoordinateOrder::ZYX>(idx, points_size, _points, param, hash_table, d_voxel_num,
                                                   voxels_temp, d_voxel_indices);
      });
      this->output_grid_size_ = {(int)param_.grid_size.z + 1, (int)param_.grid_size.y, (int)param_.grid_size.x};
    } else {
      Assertf(false, "Invalid output_order: %d", static_cast<int>(output_order));
    }

    // opt2: NO mid-pipeline host sync. The D2H memcpy of the voxel count was
    // submitted above (in-order, async) and is NOT waited on here — previously a
    // q.wait()+host read forced a host round-trip just to size the reduce_mean
    // launch, which profiling showed was the largest wall-time component after
    // opt1. Instead launch reduce_mean over max_voxels and let the kernel
    // self-guard (valid_points_num<=0 → return) on empty slots. The host reads
    // the count lazily in num_voxels() after the caller's final wait.
    int max_points_per_voxel = param_.max_points_per_voxel;
    int num_feature = param_.num_feature;
    int max_voxels = param_.max_voxels;
    ev_reduce_ = nv::linear_launch(q, (size_t)max_voxels, [=](size_t idx) {
      reduce_mean_kernel(idx, (size_t)max_voxels, voxels_temp, d_voxel_num, max_points_per_voxel, num_feature,
                         d_voxel_features);
    });
  }

  virtual void* internal_stream() override { return &queue_; }

  virtual bool last_profile(uint64_t& build_hash_ns, uint64_t& voxelization_ns,
                            uint64_t& reduce_mean_ns) override {
    if (!profiling_enabled_) return false;
    auto dur_ns = [](const sycl::event& e) -> uint64_t {
      // A default-constructed / empty event (e.g. linear_launch with num==0)
      // has no profiling info — get_profiling_info throws, so guard it.
      try {
        uint64_t s = e.get_profiling_info<sycl::info::event_profiling::command_start>();
        uint64_t en = e.get_profiling_info<sycl::info::event_profiling::command_end>();
        return en - s;
      } catch (...) {
        return 0;
      }
    };
    build_hash_ns = dur_ns(ev_build_);
    voxelization_ns = dur_ns(ev_vox_);
    reduce_mean_ns = dur_ns(ev_reduce_);
    return true;
  }

  virtual unsigned int num_voxels() override {
    // opt2: forward() no longer blocks to read the count; read it lazily from the
    // host-pinned buffer here. Valid only after the queue is idle (caller's wait).
    real_num_voxels_ = *h_real_num_voxels_;
    return real_num_voxels_;
  }
  virtual unsigned int voxel_dim() override { return param_.num_feature; }
  virtual unsigned int indices_dim() override { return 4; }
  virtual std::vector<int> grid_size() override { return output_grid_size_; }
  virtual const void* indices() override { return d_voxel_indices_; }
  virtual const void* features() override { return d_voxel_features_; }
  virtual CoordinateOrder order() override { return order_; }

 private:
  sycl::queue queue_{make_internal_queue()};

  CoordinateOrder order_ = CoordinateOrder::NoneOrder;
  VoxelizationParameter param_;
  unsigned int real_num_voxels_ = 0;
  std::vector<int> output_grid_size_;
  bool profiling_enabled_ = false;

  // Profiling events from the most recent forward() (valid only if profiling_enabled_).
  sycl::event ev_build_;
  sycl::event ev_vox_;
  sycl::event ev_reduce_;

  uint32_t* hash_table_ = nullptr;
  float* voxels_temp_ = nullptr;
  uint32_t* d_real_num_voxels_ = nullptr;
  uint32_t* h_real_num_voxels_ = nullptr;
  uint32_t* d_voxel_num_ = nullptr;
  sycl::half* d_voxel_features_ = nullptr;
  uint32_t* d_voxel_indices_ = nullptr;
  size_t hash_table_size_;
  size_t voxels_temp_size_;
  size_t voxel_features_size_;
  size_t voxel_idxs_size_;
  size_t voxel_num_size_;
};

std::shared_ptr<Voxelization> create_voxelization(VoxelizationParameter param) {
  std::shared_ptr<VoxelizationImplement> impl(new VoxelizationImplement());
  if (!impl->init(param)) {
    impl.reset();
  }
  return impl;
}

};  // namespace lidar
};  // namespace bevfusion
