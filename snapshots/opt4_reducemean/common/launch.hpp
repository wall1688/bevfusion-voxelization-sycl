// Ported from NVIDIA Lidar_AI_Solution CUDA-BEVFusion src/common/launch.cuh
// SYCL port of the launch macros + atomics.
//   cuda_linear_index       -> it.get_global_linear_id() (handled in linear_launch)
//   cuda_linear_launch(k,s,n,...) -> linear_launch(q, n, [=](size_t idx){...})
//   atomicAdd / atomicCAS   -> atomic_fetch_add / atomic_cas below
// v1 uses seq_cst for all hash-table atomics (correctness first; relax in step 5).
// SPDX-License-Identifier: MIT (NVIDIA original)

#ifndef __LAUNCH_HPP__
#define __LAUNCH_HPP__

#include <cstdint>
#include <cstddef>
#include <sycl/sycl.hpp>

namespace nv {

constexpr int LINEAR_LAUNCH_THREADS = 512;

inline size_t divup(size_t a, size_t b) { return (a + b - 1) / b; }

// ---- atomic helpers (device-side; operate on global USM pointers) ----
// Memory order: seq_cst by default (correctness-first v1). Compile with
// -DVOX_RELAXED_ATOMICS to switch to relaxed — a safe optimization because
// insert (build_hash_table) and lookup (voxelization) live in SEPARATE kernels
// serialized by the in-order queue + intervening D2H memcpy, so there is no
// cross-kernel insert/lookup race. Within each kernel the CAS / fetch_add only
// need atomicity (relaxed), not ordering: the CAS-winner uniquely owns the
// value-slot store, and num_points_per_voxel fetch_add returns distinct slots.
// Cross-kernel visibility of hash-table writes is guaranteed by queue ordering,
// independent of intra-kernel memory_order.
#ifdef VOX_RELAXED_ATOMICS
inline constexpr sycl::memory_order kAtomicOrder = sycl::memory_order::relaxed;
#else
inline constexpr sycl::memory_order kAtomicOrder = sycl::memory_order::seq_cst;
#endif

template <typename T>
inline T atomic_fetch_add(T* addr, T operand) {
  sycl::atomic_ref<T, kAtomicOrder, sycl::memory_scope::device,
                   sycl::access::address_space::global_space>
      a(*addr);
  return a.fetch_add(operand);
}

// CUDA atomicCAS(addr, compare, val) returns the OLD value.
// sycl atomic_ref::compare_exchange_strong(expected, desired) returns bool and,
// on failure, writes the actual value into `expected`. So returning `expected`
// after the call yields the old value in both success and failure cases.
inline std::uint32_t atomic_cas(std::uint32_t* addr, std::uint32_t compare, std::uint32_t val) {
  sycl::atomic_ref<std::uint32_t, kAtomicOrder, sycl::memory_scope::device,
                   sycl::access::address_space::global_space>
      a(*addr);
  std::uint32_t expected = compare;
  a.compare_exchange_strong(expected, val);
  return expected;
}

inline std::uint32_t atomic_load(std::uint32_t* addr) {
  sycl::atomic_ref<std::uint32_t, kAtomicOrder, sycl::memory_scope::device,
                   sycl::access::address_space::global_space>
      a(*addr);
  return a.load();
}

inline void atomic_store(std::uint32_t* addr, std::uint32_t val) {
  sycl::atomic_ref<std::uint32_t, kAtomicOrder, sycl::memory_scope::device,
                   sycl::access::address_space::global_space>
      a(*addr);
  a.store(val);
}

// ---- launch helper ----
// Equivalent of: cuda_linear_launch(kernel, stream, num, ...) which launches
// divup(num,512) blocks of 512 threads; the kernel receives the global 1D index
// and does its own bounds check (if (idx >= num) return;).
//
// Usage:
//   linear_launch(queue, num_points, [=](size_t idx){
//       build_hash_table_kernel(idx, num_points, points, ...);
//   });
// Returns the sycl::event for the submitted kernel so callers can use SYCL
// event profiling (requires the queue to be built with enable_profiling).
template <typename Kernel>
sycl::event linear_launch(sycl::queue& queue, size_t num, Kernel kernel) {
  if (num == 0) return sycl::event{};
  size_t blocks = divup(num, static_cast<size_t>(LINEAR_LAUNCH_THREADS));
  sycl::range<1> global{blocks * static_cast<size_t>(LINEAR_LAUNCH_THREADS)};
  sycl::range<1> local{static_cast<size_t>(LINEAR_LAUNCH_THREADS)};
  return queue.submit([&](sycl::handler& h) {
    h.parallel_for(sycl::nd_range<1>{global, local},
                   [=](sycl::nd_item<1> it) {
                     size_t idx = it.get_global_linear_id();
                     kernel(idx);
                   });
  });
}

};  // namespace nv

#endif  // __LAUNCH_HPP__
