// Ported from NVIDIA Lidar_AI_Solution CUDA-BEVFusion src/common/check.hpp
// SYCL port: Assert* macros kept (pure C++). CUDA checkRuntime/check_runtime
// removed — SYCL reports errors via sycl::exception, handled by try/catch.
// SPDX-License-Identifier: MIT (NVIDIA original)

#ifndef __CHECK_HPP__
#define __CHECK_HPP__

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>

namespace nv {

#define NVUNUSED2(a, b) \
  {                     \
    (void)(a);          \
    (void)(b);          \
  }
#define NVUNUSED(a) \
  { (void)(a); }

#define Assertf(cond, fmt, ...)                                                                                         \
  do {                                                                                                                  \
    if (!(cond)) {                                                                                                      \
      fprintf(stderr, "Assert failed. %s in file %s:%d, message: " fmt "\n", #cond, __FILE__, __LINE__, __VA_ARGS__); \
      abort();                                                                                                          \
    }                                                                                                                   \
  } while (false)

#define Asserts(cond, s)                                                                                 \
  do {                                                                                                   \
    if (!(cond)) {                                                                                       \
      fprintf(stderr, "Assert failed. %s in file %s:%d, message: " s "\n", #cond, __FILE__, __LINE__); \
      abort();                                                                                           \
    }                                                                                                    \
  } while (false)

#define Assert(cond)                                                                     \
  do {                                                                                   \
    if (!(cond)) {                                                                       \
      fprintf(stderr, "Assert failed. %s in file %s:%d\n", #cond, __FILE__, __LINE__); \
      abort();                                                                           \
    }                                                                                    \
  } while (false)

};  // namespace nv

#endif  // #ifndef __CHECK_HPP__
