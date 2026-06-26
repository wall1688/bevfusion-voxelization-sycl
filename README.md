# BEVFusion 体素化算子 SYCL 移植 — 工作说明与使用指南

> 本文件说明：做了什么、文件夹里是什么、怎么编译运行。

## 1. 这是什么

把 NVIDIA BEVFusion 的 PointPillars 激光雷达体素化 CUDA 算子（hash-table + scatter + reduce_mean，half 精度，XYZ/ZYX 坐标序）移植到 Intel SYCL，在 Intel Arc Graphics [0xb080] GPU 上跑通并优化。

- **平台**：Intel Arc Graphics [0xb080] (B390, ~29GB)，oneAPI 2025.3.3，OpenCL 后端。
- **源算子**：CUDA-BEVFusion 的 `lidar-voxelization.cu`。
- **工作目录**：`/work/bevfusion_migration/`。

## 2. 做了什么

1. **移植**：CUDA → SYCL，忠实保留 half 精度 + XYZ/ZYX 坐标序 + hash-table 开放寻址算法。3 个 kernel：`build_hash_table`（插点入 hash 表）/ `voxelization`（lookup + scatter 点特征）/ `reduce_mean`（每体素求均值输出 half）。
2. **正确性验证**：合成小数据逐 bit 对 CPU 参考（`ALL TESTS PASSED`）+ 真实 24 万点 ±1 邻接边界分析（`REAL-DATA TEST PASSED`）。
3. **性能对比**：同平台对比 hash-table 版 vs Intel dense 版 → BEVFusion 细参数下 dense OOM，只有 hash-table 能跑。
4. **性能优化**：4 项优化（relaxed 原子 / 去 host sync / 去 memset / reduce_mean 寄存器累加），累计 wall **3.5-3.8×**（240k 真实点云 1.938→0.530ms）。
5. **性能极限**：瓶颈 voxelization 是 memory-latency-bound（hash 表随机访存，算法固有），不改算法已近实用极限。

## 3. 目录结构

```
/work/bevfusion_migration/
├── README.md                          # 本文件（工作说明 + 使用指南）
├── build.sh                           # 编译脚本（编 6 个目标）
├── common/                            # 共享头文件
│   ├── launch.hpp                     # linear_launch + 原子序开关 + profiling 支持
│   ├── dtype.hpp                      # nvtype::half 等类型别名（对齐 NVIDIA API）
│   └── check.hpp                      # 校验/断言宏
├── cvcuda_ops/                        # 下一个算子移植预留目录（空，勿删）
├── lidar_voxelization/
│   ├── voxelizer.cpp                  # 核心 SYCL 体素化算子（opt4 累计版）
│   ├── voxelizer.hpp                  # 接口声明 + last_profile() 计时接口
│   ├── dense_ref/                     # B 路对比用：Intel dense 参考实现
│   │   ├── pointpillars/voxelizer.{cpp,hpp}
│   │   └── common/voxelizer_utils.hpp
│   └── test/
│       ├── correctness/               # 合成正确性测试
│       │   ├── test_voxelizer.cpp     # 源码
│       │   └── test_voxelizer         # 编译后二进制（无参数）
│       ├── real/                      # 真实点云正确性 + 性能测试
│       │   ├── test_voxelizer_real.cpp
│       │   ├── test_voxelizer_real         # baseline (seq_cst，优化前)
│       │   └── test_voxelizer_real_relaxed # opt4 (relaxed，优化后，日常用)
│       ├── profile/                   # C 路逐 kernel profiling 测试
│       │   ├── test_voxelizer_profile.cpp
│       │   ├── test_voxelizer_profile         # baseline (seq_cst)
│       │   └── test_voxelizer_profile_relaxed # opt4 (relaxed)
│       ├── bench_compare/             # B 路 hash vs dense 对比测试
│       │   ├── test_bench_compare.cpp
│       │   └── test_bench_compare     # 编译后二进制
│       └── data/
│           ├── real/                  # 真实点云（nuScenes .bin，[N,5] float32）
│           │   ├── 291e7331922541cea98122b607d24831.bin   # 240k 点
│           │   └── 3615d82e7e8546fea5f181157f42e30b.bin   # 267k 点
│           └── synthetic/             # 合成点云（均匀随机，最坏原子竞争负载）
│               ├── synth_50000.bin
│               ├── synth_100000.bin
│               ├── synth_500000.bin
│               └── synth_1000000.bin
└── test_intel_env/                    # 早期 oneAPI 学习实验（与体素化无关，环境验证用）
    ├── test.cpp / test
    ├── test_buffer.cpp / test_buffer / test_buffer_debug
    └── vector-add-usm.cpp / vector-add-usm / vector-add-host.cpp
```

**组织原则**：每个测试文件夹里源码 `.cpp` 和编译后的二进制放一起；点云按真实/合成分开；早期学习实验单独隔离在 `test_intel_env/`。

## 4. 怎么编译

宿主机有 `icpx`（容器里没有，**必须宿主机编译**）：

```bash
cd /work/bevfusion_migration
bash build.sh
```

编出 6 个二进制，自动放到对应 `test/` 子文件夹。默认 4 个目标是 seq_cst baseline，2 个 `_relaxed` 目标加 `-DVOX_RELAXED_ATOMICS`（opt4）。

## 5. 怎么运行

> **必须**带 `ONEAPI_DEVICE_SELECTOR=opencl:gpu` —— Level Zero 后端在这台机器有 bug 会段错误。
> 建议每个 SSH session 先 export 一次，后面就不用每次写了：
> ```bash
> export ONEAPI_DEVICE_SELECTOR=opencl:gpu
> ```

下面命令都假设你在 `/work/bevfusion_migration` 根目录（注意路径前缀）。

### 5.1 合成正确性测试（无参数，自己造点）
```bash
./lidar_voxelization/test/correctness/test_voxelizer
```
预期最后一行：`=== ALL TESTS PASSED ===`。

### 5.2 真实点云测试（要给 .bin 路径）
```bash
# opt4 版（快，日常用这个）
./lidar_voxelization/test/real/test_voxelizer_real_relaxed \
  lidar_voxelization/test/data/real/291e7331922541cea98122b607d24831.bin

# baseline 版（A/B 对比用）
./lidar_voxelization/test/real/test_voxelizer_real \
  lidar_voxelization/test/data/real/291e7331922541cea98122b607d24831.bin
```
可选第二参数 `runs`（默认 10）。预期：`=== REAL-DATA TEST PASSED ===`，并报 best/avg wall ms。

### 5.3 profiling（逐 kernel 计时，要 `VOX_PROFILE=1`）
```bash
# opt4
VOX_PROFILE=1 ./lidar_voxelization/test/profile/test_voxelizer_profile_relaxed \
  lidar_voxelization/test/data/real/291e7331922541cea98122b607d24831.bin 20 XYZ

# baseline
VOX_PROFILE=1 ./lidar_voxelization/test/profile/test_voxelizer_profile \
  lidar_voxelization/test/data/real/291e7331922541cea98122b607d24831.bin 20 XYZ
```
参数：`<points.bin> [runs=20] [XYZ|ZYX]`。输出 3 个 kernel（build_hash / voxelization / reduce_mean）各自的 best/avg ms + 占比 + kernel 之和 + wall + overhead + 吞吐。

> `VOX_PROFILE=1` 不开的话，queue 不记 event 时间戳，`last_profile()` 读不到 kernel 时间（只能测总 wall）。

### 5.4 B 路对比（hash vs dense）
```bash
./lidar_voxelization/test/bench_compare/test_bench_compare \
  lidar_voxelization/test/data/real/291e7331922541cea98122b607d24831.bin
```
> 注意：dense 只在粗参数（CenterPoint）下能跑；BEVFusion 细参数下 dense 会 OOM，只有 hash-table 能跑。

## 6. baseline vs `_relaxed` 的区别

同一个源码，编译选项不同：

| 二进制 | 编译选项 | 原子序 | 是哪个版本 |
|---|---|---|---|
| `test_voxelizer_real` / `test_voxelizer_profile` | 默认 | seq_cst | **baseline 优化前**（A/B 的 A 端） |
| `test_voxelizer_real_relaxed` / `test_voxelizer_profile_relaxed` | `-DVOX_RELAXED_ATOMICS` | relaxed | **opt4 优化后**（最终最优版，日常用） |

`_relaxed` 不只是"relaxed 原子"——它是 opt1(relaxed)+opt2(去sync)+opt3(去memset)+opt4(寄存器累加) 四项优化的总和。名字叫 `_relaxed` 只因为 relaxed 是唯一一个用编译开关控制的优化，拿它当后缀。`test_voxelizer`（合成）和 `test_bench_compare` 没有 `_relaxed` 变体，因为它们不做 A/B。

## 7. 性能报告

> 测量方法：逐 kernel 用 SYCL event profiling（`VOX_PROFILE=1`）取 device 时间；关键 A/B 对比用 controlled A/B（同一 SSH session 交替跑 baseline / opt4 各多轮取 best），避免 Arc GPU 跨进程 ±10%+ 时钟/热噪声。
> BEVFusion 细参数：min/max_range=(-54,-54,-5)/(54,54,3)，voxel_size=(0.075,0.075,0.2)，grid=1440×1440×40，max_voxels=160000，max_points_per_voxel=10，num_feature=5。

### 7.1 B 路：hash-table（本移植）vs dense（Intel 容器参考）

同进程、同 Arc GPU、同点云、同参数对比（CenterPoint 粗参数 0.8/0.8/8.0，grid 128×128×1，max_voxels 12000——dense 在此才能跑）：

| 点云 | [A] hash-table（本移植） | [B] dense（Intel） | voxel 数 |
|---|---|---|---|
| 50k 合成 | 1.56 ms / 32 Mpts/s | 0.44 ms / 113 | 8141≈8146 |
| 100k 合成 | 0.75 ms / 133 | 0.41 ms / 245 | 8661≈8659 |
| 500k 合成 | 2.18 ms / 230 | 0.66 ms / 761 | 8704=8704 |
| 1M 合成 | 4.02 ms / 249 | 0.98 ms / 1018 | 8704=8704 |
| 240k 真实 | 0.86 ms / 279 | 0.51 ms / 466 | 2252≈2250 |

- voxel 数一致 → 公平性验证通过。
- 粗参数下 dense 快 2~4×：grid 极小（16k cell），dense 直接 scatter 开销小；hash-table 有原子竞争 + 探测开销。
- **BEVFusion 细参数下 dense OOM（16.6GB > 15GB），只有 hash-table 能跑**。hash-table 内存绑定 num_points（细参数 ~20MB），dense 绑定 grid 大小（细参数 8300 万 cell）。所以本移植的价值是"细参数下能用"，不是"粗参数下更快"。

### 7.2 C 路：优化项

| 优化 | 改动 | 收益 |
|---|---|---|
| opt1 relaxed 原子 | 原子序 seq_cst → relaxed（insert/lookup 在不同 kernel，由 in-order queue + 中间 memcpy 序列化，无跨 kernel 竞争，relaxed 安全） | kernel 3.1× |
| opt2 去 host sync | 去掉 forward() 中段 `q.wait()`+读计数，reduce_mean 改按 max_voxels launch + kernel 自守 | wall −7~17% |
| opt3 去 memset | 砍 voxels_temp 32MB 防御性 0xff memset（读的槽全由 voxelization 写过） | wall −4~36% |
| opt4 寄存器累加 | reduce_mean 从全局 RMW 改寄存器累加器 `acc[16]` 单遍顺序读 | reduce_mean 2.2×，wall −22% |

四项叠加，opt4 = opt1+2+3+4 全开（即 `_relaxed` 二进制）。

### 7.3 累计优化结果（best wall ms，BEVFusion 细参数 XYZ）

| 点云 | baseline (seq_cst) | opt1 relaxed | opt2 +nosync | opt3 +nomemset | opt4 +reducemean | 累计加速 |
|---|---|---|---|---|---|---|
| 240k 真实 | 1.938 | 0.865 | 0.798 | 0.705 | **0.530** | **3.66×** |
| 267k 真实 | 2.305 | 0.969 | 0.902 | 0.865 | **0.666** | **3.46×** |
| 50k 合成 | 0.781 | 0.456 | 0.377 | 0.241 | **0.204** | 3.83× |
| 100k 合成 | 1.319 | 0.664 | 0.626 | 0.480 | **0.352** | 3.75× |

吞吐（kernel sum）：240k 149→587 Mpts/s（3.9×），267k 136→486 Mpts/s。

### 7.4 opt4 per-kernel 分解（best ms，GPU warm）

| 点云 | build_hash | voxelization | reduce_mean | kernel sum | wall | overhead |
|---|---|---|---|---|---|---|
| 240k 真实 | 0.055 (13%) | 0.271 (66%) | 0.083 (20%) | 0.409 | 0.530 | 0.121 |
| 267k 真实 | 0.066 (12%) | 0.356 (65%) | 0.127 (23%) | 0.549 | 0.666 | 0.117 |
| 50k 合成 | 0.023 (21%) | 0.071 (67%) | 0.013 (12%) | 0.107 | 0.204 | 0.098 |
| 100k 合成 | 0.038 (15%) | 0.156 (61%) | 0.060 (24%) | 0.255 | 0.352 | 0.098 |

### 7.5 性能极限分析

- opt4 后 **voxelization 占 kernel sum ~65%**，是瓶颈。
- voxelization 是 **memory-latency-bound，非带宽饱和**：240k 点访存量 ~12-15MB / 0.271ms ≈ 50 GB/s，远低于 Arc 峰值带宽；瓶颈是 hash_table / voxels_temp / num_points_per_voxel 的**随机访问 cache miss 延迟**，是 hash-table 算法固有（每点 lookup 一次 hash 表 + 按 voxel_id 随机散落写）。不改算法（点按 voxel 预排序等）无法显著降低。
- overhead（wall − kernel sum）稳定 ~0.10-0.12ms，主因 hash_table 4.8MB 0xff memset（empty_key 标记，insert 必需）+ 3 次 kernel launch + 最终 wait，基本不可减。
- **结论**：不改 hash-table 算法，opt4（3.5-3.8×）已接近该算法在 Arc GPU 上的实用性能极限。进一步提速需算法级改动（点排序 / 分块 / 不同数据结构），属另一阶段工作。

### 7.6 正确性

- 合成小数据：XYZ/ZYX feature 均值 vs CPU 参考（half 容差 1e-2）→ `ALL TESTS PASSED`。
- 真实点云（240k/267k）：voxel 数偏差 <0.05%，不一致处 99.8-100% 为 ±1 单 voxel 边界平移，根因是 Intel GPU float 除法非 IEEE 正确舍入（**设备固有特性，非 port bug**）→ `REAL-DATA TEST PASSED`。
- opt1-4 正确性与 baseline 完全一致（不漏点/不漏体素，voxel 数、边界平移率、feature 均值均不变）。

## 8. 注意事项

- **必须用 OpenCL 后端**：`ONEAPI_DEVICE_SELECTOR=opencl:gpu`。默认 Level Zero 后端在这台机器跑 kernel 会段错误。
- **profiling 要开 `VOX_PROFILE=1`**：否则读不到 per-kernel 时间。
- **正确性容差**：真实点云有 ~0.04% 体素数偏差，是 Intel GPU 浮点除法非 IEEE 正确舍入导致的边界体素 ±1 平移（**设备固有特性，非 bug**），测试用 ±1 邻接分析区分设备特性 vs 真 bug。合成小数据是逐 bit 精确的。
- **测量噪声**：Arc GPU 跨进程有 ±10%+ 时钟/热噪声。重要 A/B 对比要在**同一 SSH session 交替跑** baseline / opt4 各多轮，各取 best 比（不要先跑完 A 退出再跑 B）。
- **`cvcuda_ops/` 为下一个算子移植预留，不要删除。**
- **`test_intel_env/` 是早期 oneAPI 学习实验**（vector-add / buffer 冒烟测试），与体素化无关，环境验证用，可忽略。
