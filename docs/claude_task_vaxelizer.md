# BEVFusion 体素化算子移植 — 工作上下文记录

> 记录时间：2026-06-24（更新至 2026-06-25）
> 任务：把 NVIDIA BEVFusion 的体素化 CUDA 算子移植到 Intel（SYCL），在 `intel/tfcc:bevfusion` 容器里跑通。
> 严格约束：**只能在 `/work/bevfusion_migration/` 内工作，不修改其它任何目录。**

---

## 0. 领导给的 5 步路线

1. 熟悉 CUDA 算子，理解意义和计算过程 ✅
2. 熟悉 Intel oneAPI 工具链 ✅
3. 熟悉 Intel 开发环境，先调通一个简单算子 ✅
4. 将 voxelization 算子转换到 Intel 上运行 ✅ **已跑通 ALL TESTS PASSED（合成+真实点云）**
- **最终报告 → README.md**: 原 PERFORMANCE_REPORT.md 已被 README.md 取代删除(用户 2026-06-26 要求精简, 只留一份"工作说明+文件夹+用法"的 README)。Intel 机 /work/bevfusion_migration/README.md + 本机 lidar-voxelization/tmp/migration_src/README.md(md5 一致)。详细性能数据仍保留在本文档 §7c + 快照里。

---

## 1. 环境拓扑（关键，每次重连都要用）

```
本机 /home/V01/uid05044  (VMware 虚拟机，无 GPU，无 CUDA)
   │ ssh ***REDACTED***@***REDACTED***  密码: ***REDACTED***
   ▼
跳板机 ***REDACTED*** (***REDACTED***, Ubuntu 20.04, Precision 5820 Tower)
   - 有 NVIDIA Quadro P2200 (Pascal, 5GB, 驱动支持 CUDA 12.2)
   - 但没装 nvcc / CUDA toolkit (只有驱动)
   - P2200 的 FP16 是 1/64 速率，跑 half 会失真 → 不适合做性能基线
   │ ./connect_***REDACTED***.sh   (内容: ssh -b ***REDACTED*** ***REDACTED***@***REDACTED***, 密钥免密)
   ▼
Intel 机 ***REDACTED***@***REDACTED*** (***REDACTED***, Ubuntu 24.04, 内核 6.17rt-intel)
   - GPU: Intel Arc B390, ~29GB 显存, /dev/dri/card0 (sycl-ls 显示 Intel(R) Graphics [0xb080])
   - **宿主机装了完整 oneAPI 2025.3.3 在 /home/***REDACTED***/intel/oneapi** (不是 /opt/intel!)
     icpx/icx/sycl-ls 在 /home/***REDACTED***/intel/oneapi/compiler/2025.3/bin
     ~/.bashrc 已 export PATH 和 LD_LIBRARY_PATH → 交互式 shell 里 icpx 直接可用
   - **宿主机 Level Zero 后端有 bug, SYCL 程序默认用它 → 全部段错误**
     必须用 `ONEAPI_DEVICE_SELECTOR=opencl:gpu` 强制 OpenCL 后端绕开 (opencl 在宿主机上也稳定)
   - /work/ 目录 (宿主, 挂进容器), /work/bevfusion_migration 是工作目录
   - docker 镜像只有 intel/tfcc:bevfusion (7GB); 有个常驻容器 ***REDACTED***-bevfusion
   │ docker run --rm --device /dev/dri --group-add 992 --cap-add=SYS_ADMIN \
   │   -e ONEAPI_DEVICE_SELECTOR=opencl:gpu -v /work/:/work/ \
   │   --entrypoint /bin/bash intel/tfcc:bevfusion -c '...'
   ▼
容器 intel/tfcc:bevfusion (Ubuntu 24.04, Python 3.12)
   - **容器只有 oneAPI 运行时 (/opt/intel/oneapi), 没有 icpx 编译器!**
     /opt/intel/oneapi/compiler/2025.3/bin/compiler/ 下只有 llvm-spirv/llvm-ar 等运行时工具
   - bevfusion 工程是别处用 icpx 编好后拷进来的 (compile_commands.json 里有 icpx 命令)
   - OpenVINO C++ 在 /opt/intel/openvino (setupvars.sh)
   - 容器自带 BEVFusion 工程: /home/tfcc/bevfusion/ (CMake, 已编译)
   - 无 torch/IPEX/openvino-python → 是 C++ SYCL + OpenVINO C++ 栈
```

### 连接方式（用 pexpect 驱动，见 /tmp/ssh_*.py 历史脚本）
- SSH 进跳板机 → 跑 `./connect_***REDACTED***.sh` → 进 Intel 机 shell。
- docker run 用 `--entrypoint /bin/bash image -c '...'`（镜像 ENTRYPOINT 是 /bin/bash，必须 --entrypoint 覆盖）。
- 容器内执行多行命令用 base64 编码避免引号问题：`echo <b64> | base64 -d | bash`。
- 注意 PTY 单行长度限制 (~4096)，大文件不要单行 base64，用 scp。

### scp 传输路径（已弃用 scp，改用 pexpect 隧道 base64 流传）
- 本地 → 跳板：`scp -r ... ***REDACTED***@***REDACTED***:~/mig_src/` (密码 ***REDACTED***) ✅ 早期通
- 跳板 → Intel：scp 一直 exit=1 失败 ❌ (没深究 -b 绑定/密钥/host key)
- **实际可用方案**：直接在已打通的 pexpect SSH 会话里 (本机→跳板→connect_intel→intel)
  把每个文件 base64 编码切成 ≤1500 字符块 (远低于 PTY ~4096 单行限制),
  `printf %s <块> >> /tmp/mig.b64` 逐块追加, 再 `base64 -d > 目标`, `md5sum` 校验。
  7 个文件全传成功, md5 全对。脚本: /tmp/ssh_transfer_build.py, /tmp/ssh_fixbuild.py

---

## 2. 待移植的 7 个源文件

位置：本机 `/home/V01/uid05044/uid05044/code/`

| 文件 | 来源 | 性质 |
|---|---|---|
| `lidar-voxelization.cu` | NVIDIA BEVFusion (PointPillars 激光雷达分支) | **真 CUDA kernel，第4步移植目标** |
| `OpCvtColor.cpp` | NVIDIA CV-CUDA | cvcuda API 包装(非kernel) |
| `OpNonMaximumSuppression.cpp` | CV-CUDA | 同上 |
| `OpNormalize.cpp` | CV-CUDA | 同上 |
| `OpRemap.cpp` | CV-CUDA | 同上 |
| `OpResize.cpp` | CV-CUDA | 同上 |
| `OpRotate.cpp` | CV-CUDA | 同上 |

6 个 `Op*.cpp` 是 cvcuda 框架胶水（真正 kernel 在 `priv/Op*.hpp` 对应的 .cu，手上没有），不是直接翻译对象，应映射到容器已有实现。

完整 NVIDIA 仓库已下载：`/home/V01/uid05044/uid05044/code/Lidar_AI_Solution-master/`
关键头文件位置：
- `CUDA-BEVFusion/src/bevfusion/lidar-voxelization.hpp` (接口)
- `CUDA-BEVFusion/src/common/check.hpp` (Assert 宏 + checkRuntime)
- `CUDA-BEVFusion/src/common/launch.cuh` (cuda_linear_index/launch 宏)
- `CUDA-BEVFusion/src/common/dtype.hpp` (nvtype::Float3/Int3/half)

---

## 3. 三个 voxelizer 对比（已读完源码）

| 维度 | ① 你的 lidar-voxelization.cu (CUDA) | ② 容器 pointpillars/voxelizer.cpp (SYCL) | ③ 容器 voxelizer_sycl.cpp (SYCL, unified) |
|---|---|---|---|
| 算法 | hash table + atomicCAS | 稠密 pillar_buffer + 计数 | histogram (count+sum) |
| kernel 数 | 3 | 2 | 2 |
| 中途同步 | 有(D2H real_num_voxels) | 无 | 无 |
| 精度 | half 输入输出 | float | float |
| 输出内容 | 均值(已reduce) | 原始点[V,N,C](不reduce) | 4维均值 |
| 坐标序 | XYZ/ZYX | XYZ | XYZ |
| 原子 | atomicCAS+atomicAdd | atomic_fetch_add | atomic_fetch_add |

移植路线定为 **A：忠实移植 ① 的 hash-table 算法到 SYCL**（保留 half + XYZ/ZYX），②③ 作 SYCL 语法模板和正确性 oracle。

---

## 4. CUDA → SYCL 映射表（移植依据）

| CUDA | SYCL |
|---|---|
| `__global__ kernel` | `parallel_for(nd_range<1>, lambda)` |
| `cuda_linear_index` | `it.get_global_linear_id()` |
| `cuda_linear_launch(k,s,n,...)` | `nv::linear_launch(q, n, [=](size_t idx){...})` (divup(n,512) 块×512线程) |
| `atomicAdd(int*,1)` | `atomic_ref<int,seq_cst,...>::fetch_add` |
| `atomicAdd(float*,x)` | `atomic_ref<float,seq_cst,...>::fetch_add` |
| `atomicCAS(p,cmp,val)` | `atomic_ref::compare_exchange_strong` (封装成 nv::atomic_cas 返回旧值) |
| `cudaMalloc/Free` | `sycl::malloc_device<T>(n,q)` / `sycl::free(p,q)` |
| `cudaMallocHost` | `sycl::malloc_host<T>(n,q)` |
| `cudaMemsetAsync` | `q.memset(p,val,n)` |
| `cudaMemcpyAsync` D2H | `q.memcpy(h,d,n).wait()` |
| `cudaStream_t` / `cudaStreamSynchronize` | `sycl::queue`(in_order) / `q.wait()` |
| `half` / `__float2half` | `sycl::half` / `static_cast<sycl::half>(x)` |
| `uint4`/`make_uint4` | `sycl::uint4{0,x,y,z}` |
| `floorf` | `sycl::floor` |

### 关键坑
1. **hash table 内存序**：CAS 抢 key 槽后写 value 槽，lookup 读 key 后读 value。CUDA atomicCAS 隐含排序；SYCL relaxed 不保证。→ v1 全用 `seq_cst`（CAS、value 的 store/load、counter 的 fetch_add），第5步再降序优化。
2. **half 不涉及原子**：half 只用于读输入点(转float)和写输出(`__float2half`)。原子都在 uint(hash table) 和 float(voxels_temp) 上。Intel Arc half 原子弱点不影响。
3. **hash table 尺寸**：`hash_size = num_points*4`，分配按 `max_points*4`。照搬。
4. **必须用 in-order queue**：否则 build_hash_table 和 voxelization 可能乱序执行导致读 stale hash table。

---

## 5. 已完成的移植代码（本地暂存 `/tmp/migration_src/`，已 scp 到跳板 `~/mig_src/`）

```
common/dtype.hpp       nvtype POD 结构 + half=sycl::half
common/check.hpp       保留 Assert* 宏，去掉 CUDA checkRuntime
common/launch.hpp      divup + linear_launch + atomic helpers (seq_cst)
lidar_voxelization/voxelizer.hpp    接口(CoordinateOrder/VoxelizationParameter/Voxelization)
lidar_voxelization/voxelizer.cpp    3 kernel + hash table + VoxelizationImplement (核心)
lidar_voxelization/test_voxelizer.cpp  合成点云 + CPU 朴素参考做正确性校验(XYZ+ZYX)
build.sh               source setvars.sh + icpx -fsycl -std=c++17 编译
```

### 设计要点
- `nv::linear_launch(q, num, kernel)`: 开 divup(num,512)×512 线程，kernel 是 `[=](size_t idx){...}`，内部自做越界判断。
- `nv::atomic_cas(addr, compare, val)`: 用 compare_exchange_strong，返回旧值（匹配 CUDA atomicCAS 语义）。
- `VoxelizationImplement` 内部持 `sycl::queue queue_` (gpu_selector_v + in_order)，init 时用它 malloc_device。forward 的 `void* stream` 非 null 则用传入 queue。
- forward 流程照原 .cu：memset(0xff 清 hash table) → launch build_hash_table → memcpy D2H real_num_voxels → launch voxelization<order> → q.wait() → 读 h_real_num_voxels_ → launch reduce_mean。
- 测试用独立 CPU 朴素参考(按 (x,y,z) 匹配比均值，half 容差 1e-2)，不依赖 NVIDIA 硬件。

---

## 6. 第 4 步已完成 ✅ — 移植跑通 ALL TESTS PASSED

**文件已全部到位** `/work/bevfusion_migration/` (7 个文件, md5 校验通过),
**宿主机编译成功** (icpx 2025.3.3), **宿主机运行通过** (opencl 后端, 无段错误)。

### 正确的编译+运行流程（已验证）
```bash
# 1. 在宿主机上编译 (icpx 在 ~/.bashrc PATH 里, 不用 docker)
cd /work/bevfusion_migration
bash build.sh
#   内部: icpx -fsycl -std=c++17 -O2 -g -I. \
#         lidar_voxelization/voxelizer.cpp lidar_voxelization/test_voxelizer.cpp -o test_voxelizer

# 2. 在宿主机上运行 (必须用 opencl 后端绕开 Level Zero bug!)
ONEAPI_DEVICE_SELECTOR=opencl:gpu ./test_voxelizer
```
实际输出:
```
grid=4x4x4
Running on: Intel(R) Graphics [0xb080]
[XYZ] V=3 (expected 3)
[XYZ] checked 3 voxels against reference
[ZYX] coord-order check passed
=== ALL TESTS PASSED ===
HOST_RUN_RC=0
```

### 为什么宿主机直接跑没段错误
- 宿主机默认用 Level Zero 后端 → 有 bug → 段错误 (你之前遇到的)。
- `ONEAPI_DEVICE_SELECTOR=opencl:gpu` 强制 OpenCL 后端 → 绕开 Level Zero → 稳定。
- 容器之所以稳定也是因为用 opencl 后端; 宿主机+opencl 等价, 所以不用 docker 也能跑。
- 备选: 若宿主机 opencl 大负载下崩, 退回 "宿主机编译 + 容器运行"
  (`docker run ... -v /work/:/work/ intel/tfcc:bevfusion -c 'source /opt/intel/oneapi/setvars.sh; cd /work/bevfusion_migration && ONEAPI_DEVICE_SELECTOR=opencl:gpu ./test_voxelizer'`)
  宿主机编的二进制在容器里能跑 (同为 oneAPI 2025.3, ABI 兼容)。

### build.sh 关键点
- `set -euo pipefail`, 但 source setvars.sh 前后要 `set +u`/`set -u`
  (setvars.sh 内部引用未绑定变量 OCL_ICD_FILENAMES, 在 -u 下致命)。
- 宿主机没有 /opt/intel/oneapi/setvars.sh, build.sh 里 `if [ -f ... ]` 会跳过 source,
  直接用 PATH 里的 icpx。容器里有 /opt/intel/setvars.sh 会 source (但容器无 icpx, 编不了)。
  → **结论: 一律在宿主机编译。**

### 移植中修的 4 个 SYCL 编译坑 (icpx 报错)
1. `sycl::device{sycl::gpu_selector_v{}}` → `sycl::device{sycl::gpu_selector_v}`
   (gpu_selector_v 是对象不是类型, 多了 `{}` 语法错 "expected '}'")。test 里同样修。
2. 链式 `nullptr` 跨指针类型赋值 `float*=uint32_t*` 不兼容 → 改逐行赋值。
3. **SYCL 设备 lambda 不能隐式捕获 `this`** → forward() 里把用到的成员
   (param_/hash_table_/d_real_num_voxels_/d_voxel_num_/voxels_temp_/d_voxel_indices_/d_voxel_features_)
   先拷贝成局部变量, 再 `[=]` 捕获传给 kernel。
4. 统一用 voxelizer 内部 queue: 基类加 `virtual void* internal_stream()=0`,
   test 通过它拿 queue, 保证 d_points 和 hash 表在同一个 SYCL context (USM 跨 context 不可用)。
   (queue 构造: `sycl::queue{device{gpu_selector_v}, property::queue::in_order{}}`, 必须 in_order)

---

## 6b. 真实点云测试 ✅ — step1 传输 + 大数据验证（REAL-DATA TEST PASSED）

**用户要求**: 用大量真实点云测试(不只 5 个合成点); 代码+数据组织到 `/work/bevfusion_migration/lidar_voxelization/test/`。
**约束**: 只能在 /work/bevfusion_migration 内工作。

### 数据来源
- nuScenes 风格 [N,5] float32 点云, 取自本机 CUDA-CenterPoint 测试集:
  - `291e7331922541cea98122b607d24831.bin` (~240k 点)
  - `3615d82e7e8546fea5f181157f42e30b.bin` (~267k 点)

### 传输路径（已验证 md5 一致）
local → (ssh password ***REDACTED***) → jump ***REDACTED*** `~/mig_data/`
       → (scp `-o BindAddress=***REDACTED***`) → intel `***REDACTED***@***REDACTED***:/work/bevfusion_migration/lidar_voxelization/test/`
- 关键: scp 没有 `-b` (那是 ssh 的), 绑定源地址用 `scp -o BindAddress=<ip>`。
- 跳板机先 `mkdir ~/mig_data` 再 scp (scp 不能创建远端目录)。
- 两个 .bin md5 与本机一致, 已落在 `lidar_voxelization/test/`。

### 测试代码 `lidar_voxelization/test/test_voxelizer_real.cpp`
- `real_params()`: BEVFusion 真参数 min/max_range=(-54,-54,-5)/(54,54,3), voxel_size=(0.075,0.075,0.2), grid=1440×1440×40, max_voxels=160000。
- `read_bin()`: 读 [N,5] float32。
- `cpu_voxel_keys()`: CPU 参考, **精确镜像 GPU build_hash_table_kernel** (算 xi/yi/zi 后 grid 越界检查), 用 half-rounded 坐标 (GPU 吃 half)。
- main: 载入 .bin → float→half→host_half_f (CPU 参考也用 half-rounded) → XYZ+ZYX warmup+计时(chrono) → 报 voxel 数 + 与 CPU 的 key 重叠率。
- 正确性判据: `rel<0.005 && overlap>=99.5` (边界 FP 容差); ZYX==XYZ 精确等值检查。

### 当前结果与问题
- opencl 后端 240k/267k 点不段错误, 跑通。性能: bin1 XYZ best≈1.95-2.49ms, bin2 XYZ best≈2.5-2.74ms。
- **正确性已通过 (REAL-DATA TEST PASSED)**。根因与判定:
  - 重叠率 ~98.4% (1.6% voxel 不同), 但 count delta 仅 ~0.04%。
  - 决定性实验: build.sh 加 `-ffp-model=precise -fno-fast-math -fimf-precision=high` → 重叠率**不变**,
    证明不是 fast-math/倒数近似标志问题, 而是 **Intel GPU 的 div 指令本身非 IEEE-754 正确舍入**
    (基于倒数近似, 编译器标志在 Intel GPU OpenCL 后端上无法强制)。
  - **邻接分析坐实根因**: 对每个"GPU 有、CPU 没有"的 voxel key 检查单轴 ±1 邻居是否在 CPU 集:
    - bin1: gpu-only=1380, 其中 1380 (100%) 是 ±1 边界平移; delta=37/85048=0.0435% → PASS
    - bin2: gpu-only=1692, 其中 1689 (99.82%) 是 ±1 边界平移; delta=53/105852=0.050% → PASS
  - 结论: 所有不一致都是紧贴 voxel 边界的点因 GPU 除法精度漂到相邻 voxel, 是 Intel GPU 固有特性,
    **不是 port bug**。算法层面 port 完全正确 (ZYX==XYZ 精确等值, count 偏差<0.05%, 99.8~100% 差异为单 voxel 平移)。
- 测试判据: `rel<0.001 && shift_pct>=99.0` (count 偏差<0.1% 且 ≥99% 不一致为 ±1 边界平移)。

### build.sh 更新
- COMMON_FLAGS 含 `-ffp-model=precise -fno-fast-math -fimf-precision=high` (实测不改结果, 但作为好实践保留; 注释已说明真相)。
- 编两个目标: `test_voxelizer` (小合成) + `test_voxelizer_real` (真实点云)。

---

## 7. 第 5 步性能对比思路（后续）

- 正确性：SYCL 移植 vs CPU 参考（自包含）；可选 vs NVIDIA CUDA 原版(需在 P2200 装 toolkit + 完整仓库)。
- 跨平台绝对 ms：P2200-CUDA vs B390-SYCL，硬件档次差太多+P2200 half 慢，只能当"参考"，非公平。
- 真正受控对比：同 B390 上 hash-table-SYCL vs 容器 dense-SYCL②。
- 极限分析：SYCL event profiling 逐 kernel 计时 + roofline（访存密集型）+ VTune 找瓶颈。
- 优化方向：block 尺寸、降原子序(relaxed/acq_rel)、half vs float、内存合并、sub-group、USM 零拷贝。

---

## 7b. 第 5 步 B 路对比结果 ✅ — hash-table-SYCL vs dense-SYCL（同 B390）

**方法**: 把容器 Intel dense voxelizer (`pointpillars::Voxelizer`, 稠密网格法) 源码 3 文件
(voxelizer.hpp/.cpp + common/voxelizer_utils.hpp) 拷进 `lidar_voxelization/dense_ref/`，
写 `test/test_bench_compare.cpp` 同进程跑两版, 同 CenterPoint 粗参数(0.8/0.8/8.0, grid 128x128x1,
max_voxels 12000, dim 5), 同点云, 同 Arc opencl 后端, warmup+15 次 chrono 计时。
（用粗参数因 dense 分配网格大小 buffer, BEVFusion 细参数 grid 1440^3=83M cell → 16.6GB OOM, 只有 hash-table 能跑。）

**结果** (best ms / Mpts/s):

| N | [A] hash-table(我们) | [B] dense(Intel) | voxel 数 |
|---|---|---|---|
| 50k | 1.56ms / 32 | 0.44ms / 113 | 8141≈8146 |
| 100k | 0.75ms / 133 | 0.41ms / 245 | 8661≈8659 |
| 500k | 2.18ms / 230 | 0.66ms / 761 | 8704=8704 |
| 1M | 4.02ms / 249 | 0.98ms / 1018 | 8704=8704 |
| 240k真实 | 0.86ms / 279 | 0.51ms / 466 | 2252≈2250 |

**结论**:
- voxel 数一致 → 公平性验证通过(微小差是 half vs float 边界效应, 0.8m 粗 voxel 下可忽略)。
- **粗参数下 dense 快 2~4x**: grid 极小(16k cell), dense 直接 scatter 开销小; hash-table 的 atomicCAS 开放寻址有更多原子竞争+探测开销。grid 小时 hash 表开销 > dense 网格开销。预期结果。
- **BEVFusion 细参数下 dense OOM(16.6GB>15GB), 只有 hash-table 能跑** → hash-table 稀疏法的价值: 用内存换可扩展性。
- 叙事: dense 在小网格(粗voxel)场景更快; hash-table 在大网格(细voxel)场景是唯一可行方案。两者适用不同场景。

**A 路(NVIDIA P2200 参考) — 已放弃**: P2200 在跳板机 ***REDACTED***(driver 535/CUDA12.2 capable), 但无 host CUDA toolkit/sudo/现成CUDA镜像; 有 docker+nvidia-container-toolkit+外网(daocloud 镜像源可达)。两次拉取 ~4GB `docker.m.daocloud.io/nvidia/cuda:12.2.0-devel-ubuntu20.04` 均失败(exit 143, pexpect 捕获 docker pull 进度条有问题; 疑公司内网限制大镜像下载)。用户决定不做 A, 专注 C 优化。P2200 细节见记忆 nvidia-p2200-jump-host.md。

### hash-table 相对 dense 的优势（基于 B 路数据分析）
- **内存可扩展性(决定性)**: dense 分配 `pillar_buffer[num_cells,N,C]` 随体素分辨率三次方爆。粗参数(16k cell)~32MB; 细参数(8300万 cell)16.6GB OOM。hash-table 只 ~4×num_points 槽+max_voxels 输出, 细参数 ~20MB → **细参数 dense OOM, hash-table ~800× 省内存**。
- **稀疏性利用**: BEVFusion 细参数 240k 点占用率仅 ~0.1-0.3%, dense 为 99.7% 空 cell 买单, hash-table 只碰占用 voxel。体素越细越稀疏, hash-table 优势越大。
- **分辨率解耦**: hash-table 性能/内存绑定 num_points(实际负载), 与 grid 大小无关; dense 绑定 grid 大小。hash-table 让"调细 voxel 换检测精度"不爆内存。
- **扫描复杂度**: dense CompactPillars 遍历整个 grid(细参数 8300万线程), hash-table reduce_mean 只遍历 max_voxels(16万)。细参数下 dense 光压缩 kernel 就多 ~500× 工作量。
- **权衡(诚实)**: 粗参数下 dense 快 2~4x(grid 小, scatter cache 友好低竞争; hash-table atomicCAS 探测+竞争开销摊不开)。dense 赢小网格速度, hash-table 赢大网格可行性+内存。非谁绝对更好。
- **对 BEVFusion 意义**: BEVFusion 原生细体素(0.075m), dense 在其真实参数下 OOM 跑不起来; hash-table 是 Intel Arc 上**唯一能跑通 BEVFusion 原生细体素 voxelization 的方案**。价值是"能用"非"更快"。

### C 路(优化前后)计划
舞台是**细体素(大grid)场景**(hash-table 主场, 不和 dense 拼粗参数速度)。先加 SYCL event profiling 逐 kernel 计时(build_hash_table/voxelization/reduce_mean 谁慢), 再有的放矢:
1. 降原子开销: atomicCAS 内存序 seq_cst→relaxed/acq_rel(hash 表插入竞争热点)。
2. 减哈希探测: 哈希函数质量、负载因子。
3. 内存合并/sub-group 改善随机访存。
4. half vs float、block 尺寸、USM 零拷贝。

---

## 7c. 第 5 步 C 路优化结果 ✅（完成，累计 wall 3.5-3.8×）

### C-1: SYCL event profiling 逐 kernel 计时 ✅
- `common/launch.hpp`: `linear_launch` 改为返回 `sycl::event`。
- `voxelizer.cpp`: 内部 queue 经 `VOX_PROFILE` 环境变量 opt-in 加 `enable_profiling`；`forward()` 保存 3 个 kernel 的 event；新增虚函数 `last_profile(build_ns, vox_ns, reduce_ns)`。
- 新增 `test/test_voxelizer_profile.cpp`：跑 forward→wait→读 last_profile，报 3 kernel best/avg ms + 占比 + kernel-sum vs wall 的 overhead。
- bench 二进制不受影响(默认不开 profiling, 无开销)。

**baseline profiling(seq_cst, BEVFusion 细参数, XYZ, best ms)**:

| 点云 | build_hash | voxelization | reduce_mean | kernel sum | wall | overhead |
|---|---|---|---|---|---|---|
| 240k真实 | 0.484 (30%) | 0.959 (60%) | 0.165 (10%) | 1.608 | 1.938 | 0.330 (17%) |
| 267k真实 | 0.563 (29%) | 1.177 (60%) | 0.228 (12%) | 1.968 | 2.305 | 0.338 (15%) |
| 50k合成 | 0.162 (32%) | 0.252 (50%) | 0.089 (18%) | 0.502 | 0.781 | 0.278 (36%) |
| 100k合成 | 0.312 (31%) | 0.533 (53%) | 0.162 (16%) | 1.007 | 1.319 | 0.312 (24%) |

→ **voxelization 是瓶颈(~60%)**, build_hash ~30%, reduce_mean ~10-18%。overhead(memset+D2H memcpy+launch gap)小 N 时占 wall 36%。
- 注: 500k/1M 合成在细参数下 OOM(UR_RESULT_ERROR_OUT_OF_RESOURCES)——max_points=300000 截断后 300k 全 in-range 均匀点是最坏原子竞争负载, 触发 Arc OpenCL 单 kernel 资源上限。仅影响合成 scaling, 不影响真实数据。

### C-2 opt1: 降原子序 seq_cst→relaxed ✅ (大胜)
**关键洞察**: insert(build_hash_table) 和 lookup(voxelization) 在**不同 kernel**, 由 in-order queue + 中间 D2H memcpy 序列化 → 无跨 kernel insert/lookup 竞争。kernel 内 CAS/fetch_add 只需原子性(relaxed), 不需排序; 跨 kernel 可见性由 queue 顺序保证, 与 memory_order 无关。故全部原子可 relaxed。
- `common/launch.hpp`: 加 `kAtomicOrder` 编译期开关(`-DVOX_RELAXED_ATOMICS`→relaxed, 默认 seq_cst)。所有 atomic_ref 用 `kAtomicOrder`。
- `build.sh`: 默认编 seq_cst 版(test_voxelizer*/test_bench_compare); 额外编 relaxed 版(`-DVOX_RELAXED_ATOMICS`): test_voxelizer_profile_relaxed, test_voxelizer_real_relaxed。

**正确性**: relaxed 与 seq_cst **完全一致**(bin1 85085 voxels/100% 边界平移 PASS; bin2 105905/99.82% PASS)——证实无竞争分析正确, relaxed 安全。

**性能(kernel sum / wall, best ms)**:

| 点云 | seq_cst ksum | relaxed ksum | kernel加速 | seq_cst wall | relaxed wall | wall加速 |
|---|---|---|---|---|---|---|
| 240k真实 | 1.608 | 0.515 | **3.1×** | 1.938 | 0.865 | **2.24×** |
| 267k真实 | 1.968 | 0.626 | **3.1×** | 2.305 | 0.969 | 2.38× |
| 50k合成 | 0.502 | 0.185 | 2.7× | 0.781 | 0.456 | 1.71× |
| 100k合成 | 1.007 | 0.356 | 2.8× | 1.319 | 0.664 | 1.99× |

- build_hash 6-7×快(几乎全是 seq_cst 开销); voxelization 3.5-3.7×快。
- 吞吐(kernel sum): 240k 149→466 Mpts/s(3.1×), 267k 136→427 Mpts/s。
- **瓶颈转移**: relaxed 后 overhead(memset+D2H memcpy+host sync)占 wall 35-59%(小 N 更甚); reduce_mean(无原子)占 kernel sum ~35%。这俩是下两个目标。

### C-3 opt2: 消除 pipeline 中段 host sync ✅
profiling 显示 relaxed 后 wall-ksum overhead 0.27-0.35ms 是最大 wall 杠杆。根因: `forward()` 在 voxelization 后 `q.wait()`+读 `h_real_num_voxels_` 来给 reduce_mean 定 launch 规模 → 一次 host 往返打断流水线。
- 改 `voxelizer.cpp` `forward()`: 去掉中段 `q.wait()` 和 host 读; reduce_mean 按 `max_voxels` launch(不再依赖 host 读到的 real_num); `reduce_mean_kernel` 顶部加 `if(valid_points_num<=0) return;` 防 0xff memset 无效 voxel 除零; D2H memcpy 留在原位(in-order async, 不 wait); `num_voxels()` 改 lazy 读 host buffer(`real_num_voxels_ = *h_real_num_voxels_`); init 里 `*h_real_num_voxels_=0` 防首帧垃圾。
- **正确性**: relaxed+opt2 bin1 85085/100% PASS, bin2 105905/99.82% PASS —— 与 opt1 完全一致。✓
- **性能(opt1 relaxed → opt2 relaxed+nosync, best ms wall)**:

| 点云 | opt1 wall | opt2 wall | wallΔ | opt1 overhead | opt2 overhead |
|---|---|---|---|---|---|
| 240k真实 | 0.865 | 0.798 | −7.7% | 0.350 | 0.266 |
| 267k真实 | 0.969 | 0.902 | −6.9% | 0.343 | 0.255 |
| 50k合成 | 0.456 | 0.377 | −17.3% | 0.271 | 0.232 |
| 100k合成 | 0.664 | 0.626 | −5.7% | 0.309 | 0.244 |

- overhead 降 ~0.07ms(去掉的 host sync), 但**残余 ~0.25ms** 主要是 4 个 memset(hash_table 4.8MB 0xff + voxels_temp 32MB 0xff + d_voxel_num + d_real_num) —— profiling 只测 3 个 kernel event 不含 memset, 故全算进 overhead。reduce_mean 按 max_voxels(160k) launch 比 real count 多线程, kernel 略慢但被 overhead 节省抵消, 净 wall 改善。
- **累计加速(原始 seq_cst → opt2)**: 240k wall 1.938→0.798 = **2.43×**; 267k 2.305→0.902 = **2.56×**。
- 快照: `/tmp/migration_snapshots/opt2_nosync_2026-06-25/`(md5 清单同目录 .md5)。

### C-4 opt3: 砍 voxels_temp memset ✅
残余 overhead ~0.25ms 主因 voxels_temp(32MB) 的 0xff memset。分析: reduce_mean 只读 valid voxel 的 [0,valid) 点槽, 这些槽全由 voxelization 写过(首 max_pts 个点 current_num<max_pts 必写); 故 0xff memset 防御性、可去。hash_table 的 0xff memset**保留**(empty_key 标记, insert 需要); d_voxel_num/d_real_num 的 0 memset**保留**(fetch_add 计数器)。
- 改: 删 `forward()` 里 `q.memset(voxels_temp_, 0xff, voxels_temp_size_);`。
- **正确性**: bin1 85085/100% PASS, bin2 105905/99.82% PASS —— 与 opt2 完全一致。✓
- **性能(opt2 → opt3, best ms wall)**:

| 点云 | opt2 wall | opt3 wall | wallΔ | opt2 overhead | opt3 overhead |
|---|---|---|---|---|---|
| 240k真实 | 0.798 | 0.705 | −11.7% | 0.266 | 0.153 |
| 267k真实 | 0.902 | 0.865 | −4.1% | 0.255 | 0.149 |
| 50k合成 | 0.377 | 0.241 | −36.0% | 0.232 | 0.098 |
| 100k合成 | 0.626 | 0.480 | −23.3% | 0.244 | 0.113 |

- overhead 降 ~0.10-0.13ms(32MB memset 去掉)。小 N 受益最大(50k −36%, memset 原占主导)。
- **累计加速(原始 seq_cst → opt3)**: 240k wall 1.938→0.705 = **2.75×**; 267k 2.305→0.865 = **2.67×**; 50k 0.781→0.241 = 3.24×; 100k 1.319→0.480 = 2.75×。
- 快照: `/tmp/migration_snapshots/opt3_nomemset_2026-06-25/`。
- 残余瓶颈: voxelization ~50% kernel sum, reduce_mean ~35%, overhead ~0.15ms(hash_table 4.8MB 0xff memset + launch + wait)。

### C-5 opt4: reduce_mean 寄存器累加 ✅
reduce_mean 原 ~35% share, memory-bound(读 voxels_temp ~17MB 随机)。原 kernel 每 (feature,point) 迭代对 `voxels_temp[offset+f]` 做全局 read-modify-write。改: 寄存器累加器 `acc[16]`, 单遍顺序读 valid 点(point-major 布局=连续地址), 末尾一次写 mean。去掉中间全局写。
- 改 `reduce_mean_kernel`: 双层循环→单遍 `for p: for f: acc[f]+=pt[f]`, 末尾 `out[f]=(half)(acc[f]/valid)`。
- **正确性**: test_voxelizer 小合成 ALL TESTS PASSED(校验 feature 均值 vs CPU 参考, half 容差) ✓; test_voxelizer_real_relaxed bin1/bin2 邻接 PASS ✓。
- **测量坑**: 首次 profile5 显示 opt4 wall 反而变差(240k 0.858)——是 run-to-run 噪声(Arc GPU 跨 binary run 时钟/热状态漂移, opt3 round1 也虚高 0.98)。**改用 controlled A/B**: 同 session 交替跑 opt3/opt4 各 3 轮, 取 best。
- **controlled A/B (240k真实, best of 3 rounds)**: opt3 wall 0.661 → opt4 wall **0.515** (−22%); reduce_mean 0.180→0.082 (2.2×)。voxelization 0.282→0.259(略快, 噪声内但 opt4 一致更低)。
- **opt4 最终 clean 数字(GPU warm, best ms)**:

| 点云 | build_hash | voxelization | reduce_mean | kernel sum | wall | overhead |
|---|---|---|---|---|---|---|
| 240k真实 | 0.055 | 0.271 (66%) | 0.083 | 0.409 | 0.530 | 0.121 |
| 267k真实 | 0.066 | 0.356 (65%) | 0.127 | 0.549 | 0.666 | 0.117 |
| 50k合成 | 0.023 | 0.071 (67%) | 0.013 | 0.107 | 0.204 | 0.098 |
| 100k合成 | 0.038 | 0.156 (61%) | 0.060 | 0.255 | 0.352 | 0.098 |

- 快照: `/tmp/migration_snapshots/opt4_reducemean_2026-06-25/`。
- 残余: voxelization ~65% (最大, hash 表随机访存, 难优化); overhead ~0.10-0.12ms (hash_table 4.8MB 0xff memset + launch + wait, 基本不可减)。

### C 路累计优化总表 (best wall ms, BEVFusion 细参数 XYZ)

| 点云 | baseline seq_cst | opt1 relaxed | opt2 +nosync | opt3 +nomemset | opt4 +reducemean | 累计加速 |
|---|---|---|---|---|---|---|
| 240k真实 | 1.938 | 0.865 | 0.798 | 0.705 | **0.530** | **3.66×** |
| 267k真实 | 2.305 | 0.969 | 0.902 | 0.865 | **0.666** | **3.46×** |
| 50k合成 | 0.781 | 0.456 | 0.377 | 0.241 | **0.204** | 3.83× |
| 100k合成 | 1.319 | 0.664 | 0.626 | 0.480 | **0.352** | 3.75× |

(opt3→opt4 用 controlled A/B 的 clean 数字; opt1-3 单 run best 有 ±10% 噪声但趋势可靠。)

### C-6 opt5(待评估): voxelization 哈希访存
voxelization 现 ~65% share, 是最大 kernel。热点: 逐点 lookup_hash_table(relaxed atomic_load 探测, 随机读 hash_table) + atomic_fetch_add(num_points_per_voxel) + 拷贝 feature 到 voxels_temp(随机写)。难点: hash 表随机访存是算法固有。可选方向(收益不确定, 高风险):
- 点按 voxel id 预排序(radix sort ~ms, 可能得不偿失)改善局部性。
- hash 函数质量减探测链。
- non-atomic 读 hash_table(voxelization 期间只读, build 已完成; relaxed atomic_load≈plain load, 收益微)。
- 评估后若无可行收益 → 收尾写最终报告(Task 16)。

---

## 8. 已验证事实

- **移植已跑通**: 宿主机 icpx 编译 + 宿主机 opencl 后端运行 test_voxelizer, ALL TESTS PASSED, 无段错误。第 4 步完成。
- **真实点云已传**: 2 个 nuScenes .bin (240k/267k 点) 在 `lidar_voxelization/test/`, md5 一致。test_voxelizer_real opencl 后端不段错误, 跑通并计时。
- **真实数据正确性已通过**: REAL-DATA TEST PASSED。重叠率 ~98.4% 的缺口经邻接分析证明 99.8~100% 是 ±1 单 voxel 边界平移, 根因是 Intel GPU float 除法非 IEEE 正确舍入 (编译器标志无法强制), 非 port bug。
- **宿主机有完整 oneAPI**: icpx 2025.3.3 在 /home/***REDACTED***/intel/oneapi, 交互 shell 直接可用 (不需 setvars)。
- **宿主机 sycl-ls (opencl:gpu) 认到 GPU**: Intel(R) Graphics [0xb080] OpenCL 3.0 NEO。
- **宿主机 Level Zero 后端有 bug**: 默认后端, 跑 SYCL 段错误; 必须用 opencl 后端绕开。
- **容器无 icpx**: intel/tfcc:bevfusion 只有运行时 (/opt/intel/oneapi), 编译器前端被裁掉; 一律在宿主机编译。
- build.sh 的 `source setvars.sh` 必须包在 `set +u`/`set -u` 里 (OCL_ICD_FILENAMES 未绑定变量问题)。
- B390 GPU 可用: 用户 4 个 vector-add 测试 + 容器 test_pointpillars_voxelizer --synthetic 都在 GPU 上跑通。
- 容器 build.sh 模式: `source setvars.sh && source openvino/setupvars.sh && cmake .. && cmake --build`。
- 容器 PointPillars voxelizer 已自检通过 (V=2, "Synthetic voxelizer check passed")。
- /work/bevfusion_migration 已有用户建的空目录 common/ cvcuda_ops/ lidar_voxelization/ 和 4 个 vector-add 测试。
- **B 路对比已完成**: test_bench_compare 同进程跑 hash-table(我们) vs dense(Intel pointpillars) 同 CenterPoint 粗参数同数据同 Arc opencl。voxel 数一致(公平性通过); 粗参数 dense 快 2~4x; 细参数 dense OOM 只有 hash-table 能跑。见 §7b。
- **容器 dense voxelizer 算法**: `pointpillars::Voxelizer` 2 kernel(ScatterPoints 逐点原子入 dense pillar + CompactPillars 逐 cell 原子压缩), 分配网格大小 buffer。源码 3 文件自包含(voxelizer.hpp/.cpp + common/voxelizer_utils.hpp, 仅依赖 sycl+cstdint), 已拷进 `lidar_voxelization/dense_ref/`。
- **容器预编译二进制 test_pointpillars_voxelizer 直接跑报 libsycl.so.8 找不到** —— 因没 source 容器 setvars(LD_LIBRARY_PATH); 需靠容器 entrypoint 或 source setvars 才跑得起来。故 B 路选择拷源码自编而非用预编译二进制。
- **Intel 机 docker 默认被 mask**: daemon 起不来, 需 `sudo systemctl unmask docker/containerd && start containerd && start docker` 修复(用户 2026-06-25 已修)。
- **本机是 VM 无真实 GPU/CPU**: 真实 Intel Arc GPU+CPU 只在 Intel 服务器, GPU 运行必须 ssh 过去。本机只能编辑代码/生成数据/写脚本(有 numpy 1.26.4)。
- **NVIDIA P2200 在跳板机**(非 Intel 机): driver 535/CUDA12.2 capable, 但无 host toolkit/sudo/现成镜像, A 路拉镜像失败已放弃。
- **记忆文件已建**: bevfusion-intel-env.md(环境+docker unmask)、env-vm-vs-intel-host.md(VM vs Intel+GPU清单)、nvidia-p2200-jump-host.md(P2200+网络)、intel-gpu-fp-division.md(GPU除法非正确舍入+±1邻居判定)、save-stable-snapshot-each-step.md(每步存快照)、arc-gpu-perf-measurement-noise.md(跨binary噪声+controlled A/B)。
- **C 路优化已完成(opt1-4)**: SYCL event profiling 逐 kernel 计时 → 4 项优化(relaxed 原子/去 host sync/砍 memset/reduce_mean 寄存器累加), 累计 wall 3.5-3.8×(240k 1.938→0.530ms), 正确性全程一致。详见 §7c。
- **性能极限已分析**: opt4 后 voxelization ~65% share, ~50GB/s 远低于 Arc 峰值带宽 → memory-latency-bound(hash 表随机访存, 算法固有), 非 atomic 读无收益, 不改算法已近极限。
- **Arc GPU 测量噪声**: 跨 binary run ±10%+ 时钟/热漂移; 重要 A/B 用 controlled A/B(同 session 交替多轮取 best)。profile5 曾被误判, controlled A/B 纠正。
- **优化快照已存**: `lidar-voxelization/tmp/migration_snapshots/{opt1_relaxed,opt2_nosync,opt3_nomemset,opt4_reducemean}_2026-06-25/`(各含 md5 清单, 可回退复现; 持久化, 重启不丢)。
- **文档 README.md**(取代原 PERFORMANCE_REPORT.md, 用户 2026-06-26 要求精简): 工作说明+文件夹结构+使用指南+性能报告, 全中文无致谢。Intel 机 /work/bevfusion_migration/README.md + 本机 lidar-voxelization/tmp/migration_src/README.md(md5 一致)。详细性能数据另见本文档 §7c。
- **build.sh 现编 6 个目标**: test_voxelizer / test_voxelizer_real / test_bench_compare(均 seq_cst 默认) + test_voxelizer_profile / test_voxelizer_profile_relaxed / test_voxelizer_real_relaxed(relaxed 用 -DVOX_RELAXED_ATOMICS)。profiling 运行时 `VOX_PROFILE=1`。

---

## 9. 文件清单与位置

> **持久化根目录（2026-06-26 起为本任务本机 source of truth）**: `/home/V01/uid05044/uid05044/code/lidar-voxelization/`
> 含: 本文档 + `Lidar_AI_Solution-master/`(源码仓库) + `tmp/`(下表)。`/tmp/migration_src`、`/tmp/migration_snapshots`、`/tmp/ssh_*.py` 是**易失工作副本**(本机重启会清), 已全部镜像到 `lidar-voxelization/tmp/` 持久保存。Intel 机 `/work/bevfusion_migration/` 仍有完整源码+二进制+报告副本。

| 位置 | 内容 |
|---|---|
| 本机 `/home/V01/uid05044/uid05044/code/lidar-voxelization/` | **持久化根目录**: 本文档 + `Lidar_AI_Solution-master/` 源码仓库 + `tmp/`(下三行) |
| 本机 `lidar-voxelization/tmp/migration_src/` | 移植产出最新版(source of truth, =opt4, 与 /tmp 副本 md5 一致): voxelizer.{hpp,cpp} + common/{launch.hpp,dtype.hpp,check.hpp} + test/{correctness,real,profile,bench_compare}/*.cpp + dense_ref/{pointpillars/voxelizer.{hpp,cpp}, common/voxelizer_utils.hpp} + test/data/{real,synthetic}/*.bin + build.sh + README.md |
| 本机 `lidar-voxelization/tmp/migration_snapshots/` | 优化快照(每稳定最优版本): opt1_relaxed / opt2_nosync / opt3_nomemset / opt4_reducemean (各含 md5 清单 .md5, 已 md5 校验完整) |
| 本机 `lidar-voxelization/tmp/ssh_scripts/` | 全部 ssh_*.py 驱动脚本(transfer_build/fixbuild/hostbuild/scp_bins2/realbuild/realrerun/neighb/benchbuild/benchrerun*/profile*/ab/opt4final/report/verify*/reorg/restore/upreadme/senddocs/listintel/finaltree 等) |
| 本机 `lidar-voxelization/tmp/run_logs/` | profile_dump*.txt / ab_dump.txt / opt4_final.txt / report_xfer.txt / intel_list.txt / reorg_intel.txt / finaltree.txt 等运行输出日志 |
| 本机 `/tmp/migration_src`、`/tmp/migration_snapshots`、`/tmp/ssh_*.py` | **易失工作副本**(本机重启会清); 内容已镜像到上面 `lidar-voxelization/tmp/`, 优先用持久路径 |
| 跳板机 `~/mig_data/` | scp 中转(真实/合成 .bin) |
| **Intel 机 `/work/bevfusion_migration/`** | **Intel 侧最终工作目录**(2026-06-26 重组后): README.md(工作说明+性能报告, 取代原 PERFORMANCE_REPORT.md) + build.sh + common/*.hpp + cvcuda_ops/(空, 下个任务预留, 勿删) + lidar_voxelization/{voxelizer.{hpp,cpp}, dense_ref/} + lidar_voxelization/test/{correctness,real,profile,bench_compare}/(各含 .cpp 源码 + 编译后二进制, 6 个二进制重编通过) + lidar_voxelization/test/data/{real(2真实.bin),synthetic(4 synth.bin)} + test_intel_env/(早期 vector-add/buffer 实验) |
| 本机 `~/.claude/projects/-home-V01-uid05044/memory/` | 记忆: MEMORY.md + bevfusion-voxelization-port-project.md(任务指针) + bevfusion-intel-env.md + env-vm-vs-intel-host.md + nvidia-p2200-jump-host.md + intel-gpu-fp-division.md + save-stable-snapshot-each-step.md + arc-gpu-perf-measurement-noise.md |
| 本机 `/home/V01/uid05044/uid05044/code/lidar-voxelization/claude_task_vaxelizer` | 本上下文文件(持久化, 重启不丢) |

---

## 10. 下次继续点（压缩后从这里接）

**当前状态**: 第4步全通过; 第5步 **全部完成** ✅ — B 路同平台对比✅, A 路放弃, C 路优化 opt1-4✅(累计 wall **3.5-3.8×**) + 性能极限分析✅, 文档 README.md(工作说明+性能报告, 取代原 PERFORMANCE_REPORT.md)。**目录重组✅(2026-06-26)**: Intel 机 + 本机 test/ 按用途分子文件夹, 二进制重编通过 + 冒烟 ALL TESTS PASSED, 详见 §9。
- 已存快照: `lidar-voxelization/tmp/migration_snapshots/{opt1_relaxed,opt2_nosync,opt3_nomemset,opt4_reducemean}_2026-06-25/`(各含 md5 清单, 持久化)。每得一个稳定最优版本都存快照(用户要求)。
- **测量教训**: Arc GPU 跨 binary run 有 ±10%+ 时钟/热噪声。单 run best 不可靠做 A/B; 重要对比用 controlled A/B(同 session 交替跑多轮取 best)。profile5 曾误判 opt4 变慢, controlled A/B 纠正。

**下一个任务（待用户启动）**: cvcuda 算子 CUDA→SYCL 移植, 工作目录 `/work/bevfusion_migration/cvcuda_ops/`(空, 已预留, 勿删)。体素化算子移植至此收尾。

**C 路已完成项**:
1. ✅ opt1 降原子序 seq_cst→relaxed(kernel 3.1×)。
2. ✅ opt2 消除 host sync。
3. ✅ opt3 砍 voxels_temp memset。
4. ✅ opt4 reduce_mean 寄存器累加(累计 wall 3.5-3.8×)。
5. opt5 voxelization: 经分析是 memory-latency-bound(hash 表随机访存, 算法固有), 非 atomic 读无收益, 属算法级改动, 留后续。
- **累计 baseline→opt4 best wall**: 240k 1.938→0.530ms(3.66×), 267k 2.305→0.666ms(3.46×)。
- **性能极限**: voxelization ~65% share, ~50GB/s(远低于 Arc 峰值带宽)→ latency-bound 非 bandwidth-bound; 不改算法已近极限。

**若用户要继续**: 可做 (a) opt5 算法级(点按 voxel 排序改善局部性, radix sort 成本需评估); (b) Task 13 统一 benchmark 框架(多规模 scaling 自动化); (c) 把 opt4 relaxed+nosync+nomemset+reducemean 设为默认 build(目前默认仍 seq_cst 便于 A/B)。

**复用命令**(宿主机, 重组后新路径):
```
ssh ***REDACTED***@***REDACTED***  # 密码 ***REDACTED***
./connect_***REDACTED***.sh          # → ***REDACTED***@***REDACTED***
cd /work/bevfusion_migration && bash build.sh
export ONEAPI_DEVICE_SELECTOR=opencl:gpu
./lidar_voxelization/test/correctness/test_voxelizer                                          # 合成正确性
./lidar_voxelization/test/real/test_voxelizer_real_relaxed lidar_voxelization/test/data/real/291e7331922541cea98122b607d24831.bin   # 真实点云 opt4
VOX_PROFILE=1 ./lidar_voxelization/test/profile/test_voxelizer_profile_relaxed lidar_voxelization/test/data/real/291e7331922541cea98122b607d24831.bin 20 XYZ   # 逐kernel profiling
```
代码改动: 本机编辑 `/tmp/migration_src/`, 再用 ssh base64 分块传 intel (pexpect 模板见 /tmp/ssh_benchrerun2.py)。约束: 只改 /work/bevfusion_migration 内。

**已有 baseline 数字**(BEVFusion 细参数, test_voxelizer_real): bin1 XYZ best≈1.95-2.49ms, bin2≈2.5-2.74ms。
**B 路对比数字**(粗参数): 见 §7b 表。
