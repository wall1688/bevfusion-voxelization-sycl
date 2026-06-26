import pexpect, sys, re, base64

def connect():
    cmd = 'ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15 ***REDACTED***@***REDACTED***'
    c = pexpect.spawn(cmd, timeout=60, encoding='utf-8')
    c.logfile_read = sys.stdout
    i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
    if i == 1:
        c.sendline('yes'); c.expect('password:')
    c.sendline('***REDACTED***')
    c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
    return c

def run(c, cmd, timeout=90, marker='ZZENDPROBE_9281'):
    c.sendline(cmd + f' ; echo {marker}_EXIT=$?')
    c.expect(re.escape(marker) + r'_EXIT=(\d+)', timeout=timeout)
    return c.match.group(1)

c = connect()
c.sendline('echo CONN_OK'); c.expect('CONN_OK', timeout=15)
print("\n[JUMP HOST OK]\n")

print("\n===== 进入 Intel 机 =====")
c.sendline('./connect_***REDACTED***.sh')
c.expect(['***REDACTED***', pexpect.TIMEOUT], timeout=60)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('echo INTEL_OK'); c.expect('INTEL_OK', timeout=20)
print("\n[INTEL HOST OK]\n")

print("\n--- docker 是否安装 / 镜像列表 ---")
run(c, 'which docker; docker images 2>/dev/null', timeout=60)

print("\n--- 目标镜像 inspect (Env/Cmd/Entrypoint) ---")
run(c, 'docker image inspect intel/tfcc:bevfusion 2>/dev/null | grep -iE "Cmd|Entrypoint|Env|WorkingDir" -A1 | head -60', timeout=60)

# Build read-only inspection script, base64 to avoid quoting issues
inner = r'''
set +e
echo "### whoami/host/os"
whoami; hostname; cat /etc/os-release 2>/dev/null | head -4
echo "### compilers"
which icpx icx dpcpp clang++ 2>/dev/null
icpx --version 2>/dev/null | head -2
echo "### oneapi root"
ls /opt/intel/oneapi 2>/dev/null
ls /opt/intel/oneapi/setvars.sh 2>/dev/null || echo NO_SETVARS
echo "### sycl-ls"
sycl-ls 2>/dev/null || echo NO_SYCL_LS
echo "### xpu-smi"
xpu-smi discovery 2>/dev/null | head -20 || echo NO_XPU_SMI
echo "### python"
python3 --version 2>/dev/null
echo "### pip pkgs (torch/intel/ov/onnx/sycl)"
python3 -m pip list 2>/dev/null | grep -iE "torch|intel-extension|openvino|onnx|dpctl|sycl|onec|cuda|tensorrt|numba" || echo none
echo "### torch + xpu"
python3 -c "import torch;print('torch',torch.__version__);print('xpu_avail',torch.xpu.is_available());print('xpu_cnt',torch.xpu.device_count())" 2>/dev/null || echo NO_TORCH
echo "### ipex"
python3 -c "import intel_extension_for_pytorch as ipex;print('ipex',ipex.__version__)" 2>/dev/null || echo NO_IPEX
echo "### openvino"
python3 -c "import openvino;print('ov',openvino.__version__)" 2>/dev/null || echo NO_OV
echo "### dpctl"
python3 -c "import dpctl;print('dpctl',dpctl.__version__)" 2>/dev/null || echo NO_DPCTL
echo "### bevfusion/voxel 相关文件"
find / -path /proc -prune -o -path /sys -prune -o -path /dev -prune -o \( -iname '*bevfusion*' -o -iname '*voxel*' \) -print 2>/dev/null | head -30
echo "### 工作目录"
ls -la /workspace 2>/dev/null | head -20; echo "---"; ls -la /work 2>/dev/null | head -20; echo "---"; ls /opt 2>/dev/null
echo "### 容器内关键 env"
env | grep -iE 'ONEAPI|SYCL|LD_LIBRARY|PYTHONPATH|^PATH=' | head -20
echo "### END_INNER"
'''
b64 = base64.b64encode(inner.encode()).decode()

print("\n--- 进容器只读探查 (docker run --rm, 不挂载/不写) ---")
run(c, f'docker run --rm --device /dev/dri --group-add 992 --cap-add=SYS_ADMIN -e ONEAPI_DEVICE_SELECTOR=opencl:gpu intel/tfcc:bevfusion bash -c \'echo {b64} | base64 -d | bash\'',
    timeout=420, marker='ZZENDPROBE_9281')

c.sendline('exit')
c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
c.sendline('exit')
c.expect(pexpect.EOF, timeout=10)
print("\n[ALL DONE]\n")
