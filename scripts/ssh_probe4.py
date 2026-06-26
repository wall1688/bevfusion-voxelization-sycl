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

def run(c, cmd, timeout=420, marker='ZZENDPROBE_9281'):
    c.sendline(cmd + f' ; echo {marker}_EXIT=$?')
    c.expect(re.escape(marker) + r'_EXIT=(\d+)', timeout=timeout)
    return c.match.group(1)

c = connect()
c.sendline('echo CONN_OK'); c.expect('CONN_OK', timeout=15)
c.sendline('./connect_***REDACTED***.sh')
c.expect(['***REDACTED***', pexpect.TIMEOUT], timeout=60)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('echo INTEL_OK'); c.expect('INTEL_OK', timeout=20)
print("\n[INTEL HOST OK]\n")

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
sycl-ls 2>&1 | head -20 || echo NO_SYCL_LS
echo "### xpu-smi"
xpu-smi discovery 2>&1 | head -20 || echo NO_XPU_SMI
echo "### python"
python3 --version 2>/dev/null
echo "### pip pkgs"
python3 -m pip list 2>/dev/null | grep -iE "torch|intel-extension|openvino|onnx|dpctl|sycl|onec|cuda|tensorrt|numba" || echo none
echo "### torch + xpu"
python3 -c "import torch;print('torch',torch.__version__);print('xpu_avail',torch.xpu.is_available());print('xpu_cnt',torch.xpu.device_count())" 2>&1 | head -10 || echo NO_TORCH
echo "### ipex"
python3 -c "import intel_extension_for_pytorch as ipex;print('ipex',ipex.__version__)" 2>&1 | head -5 || echo NO_IPEX
echo "### openvino"
python3 -c "import openvino;print('ov',openvino.__version__)" 2>&1 | head -5 || echo NO_OV
echo "### dpctl"
python3 -c "import dpctl;print('dpctl',dpctl.__version__)" 2>&1 | head -5 || echo NO_DPCTL
echo "### /home/tfcc 内容"
ls -la /home/tfcc 2>/dev/null | head -30
echo "### bevfusion 目录"
ls -la /home/tfcc/bevfusion 2>/dev/null | head -40
echo "### bevfusion/voxel 文件搜索"
find /home -path /proc -prune -o \( -iname '*bevfusion*' -o -iname '*voxel*' \) -print 2>/dev/null | head -40
echo "### 工作目录"
ls -la /workspace 2>/dev/null | head -20; echo "--- /work ---"; ls -la /work 2>/dev/null | head -20
echo "### 容器内 env"
env | grep -iE 'ONEAPI|SYCL|LD_LIBRARY|PYTHONPATH|^PATH=' | head -20
echo "### END_INNER"
'''
b64 = base64.b64encode(inner.encode()).decode()

print("\n--- 进容器只读探查 (修正 entrypoint) ---")
run(c, f'docker run --rm --device /dev/dri --group-add 992 --cap-add=SYS_ADMIN -e ONEAPI_DEVICE_SELECTOR=opencl:gpu --entrypoint /bin/bash intel/tfcc:bevfusion -c \'echo {b64} | base64 -d | bash\'',
    timeout=480)

c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
print("\n[ALL DONE]\n")
