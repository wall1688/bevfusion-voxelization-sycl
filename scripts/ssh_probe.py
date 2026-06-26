import pexpect, sys

cmd = 'ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15 ***REDACTED***@***REDACTED***'
child = pexpect.spawn(cmd, timeout=60, encoding='utf-8')
child.logfile_read = sys.stdout

i = child.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1:
    child.sendline('yes')
    child.expect('password:')
child.sendline('***REDACTED***')

# Wait for a shell prompt
child.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
child.sendline('echo ===MARKER_CONNECTED===')
child.expect('===MARKER_CONNECTED===', timeout=20)
print("\n[CONNECTED]\n")

def run(c, timeout=90):
    child.sendline(c + ' ; echo ===DONE_EXIT=$?===')
    child.expect('===DONE_EXIT=([0-9]+)===', timeout=timeout)
    return child.match.group(1)

# 1. Run the connect script the user asked for
print("\n##### ./connect_***REDACTED***.sh #####")
run('./connect_***REDACTED***.sh', timeout=120)

# 2. Gather environment for the porting analysis
print("\n##### WHOAMI / PWD #####")
run('whoami; pwd')
print("\n##### OS #####")
run('cat /etc/os-release 2>/dev/null | head -5; uname -a')
print("\n##### GPU/ACCELERATOR (lspci) #####")
run('lspci 2>/dev/null | grep -iE "vga|display|3d|intel|nvidia" || echo no_lspci')
print("\n##### NVIDIA #####")
run('nvidia-smi 2>/dev/null | head -20 || echo no_nvidia_smi')
print("\n##### Intel oneAPI / SYCL / DPCPP #####")
run('which icpx icx dpcpp syclcc 2>/dev/null; echo "---"; ls /opt/intel/oneapi 2>/dev/null || echo no_oneapi')
print("\n##### Intel XPU (sycl-ls) #####")
run('sycl-ls 2>/dev/null || echo no_sycl_ls')
print("\n##### xpu-smi #####")
run('xpu-smi discovery 2>/dev/null | head -30 || echo no_xpu_smi')
print("\n##### Python / torch /框架 #####")
run('python3 --version 2>/dev/null; pip3 list 2>/dev/null | grep -iE "torch|intel|onnx|tensorrt|cuda|sycl|dpctl|oneccl" || echo no_pip_pkgs')
print("\n##### connect_***REDACTED***.sh 内容 #####")
run('cat ./connect_***REDACTED***.sh 2>/dev/null || echo no_script')
print("\n##### HOME / 工作目录内容 #####")
run('ls -la ~ 2>/dev/null | head -40')

child.sendline('exit')
child.expect(pexpect.EOF, timeout=10)
