// Ported from NVIDIA Lidar_AI_Solution CUDA-BEVFusion src/common/dtype.hpp
// SYCL port: POD structs kept identical; half now aliases sycl::half.
// SPDX-License-Identifier: MIT (NVIDIA original)

#ifndef __DTYPE_HPP__
#define __DTYPE_HPP__

#include <sycl/sycl.hpp>

namespace nvtype {

struct Int2 {
  int x, y;
  Int2() = default;
  Int2(int x, int y = 0) : x(x), y(y) {}
};

struct Int3 {
  int x, y, z;
  Int3() = default;
  Int3(int x, int y = 0, int z = 0) : x(x), y(y), z(z) {}
};

struct Float2 {
  float x, y;
  Float2() = default;
  Float2(float x, float y = 0) : x(x), y(y) {}
};

struct Float3 {
  float x, y, z;
  Float3() = default;
  Float3(float x, float y = 0, float z = 0) : x(x), y(y), z(z) {}
};

struct Float4 {
  float x, y, z, w;
  Float4() = default;
  Float4(float x, float y = 0, float z = 0, float w = 0) : x(x), y(y), z(z), w(w) {}
};

// Original nvtype::half was an opaque type tag; real math used cuda_fp16.
// In SYCL we map it directly to sycl::half (_Float16).
using half = sycl::half;

};  // namespace nvtype

#endif  // __DTYPE_HPP__
