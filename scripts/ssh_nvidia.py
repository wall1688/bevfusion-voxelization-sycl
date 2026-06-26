import pexpect, sys, re

cmd = 'ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15 ***REDACTED***@***REDACTED***'
c = pexpect.spawn(cmd, timeout=60, encoding='utf-8')
c.logfile_read = sys.stdout
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1:
    c.sendline('yes'); c.expect('password:')
c.sendline('***REDACTED***')
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)

def run(cmd, timeout=60, marker='ZZNV_5512'):
    c.sendline(cmd + f' ; echo {marker}_EXIT=$?')
    c.expect(re.escape(marker) + r'_EXIT=(\d+)', timeout=timeout)

print("\n=== 跳板机 nvidia-smi ===")
run('nvidia-smi 2>&1 | head -25')
print("\n=== 跳板机 lspci VGA/3D/NVIDIA ===")
run('lspci 2>/dev/null | grep -iE "vga|3d|display|nvidia"')
print("\n=== 跳板机 nvcc ===")
run('which nvcc 2>/dev/null && nvcc --version 2>/dev/null | tail -3 || echo NO_NVCC')
print("\n=== 跳板机 /usr/local cuda ===")
run('ls /usr/local/ 2>/dev/null | grep -i cuda || echo no_cuda_dir')
print("\n=== 跳板机 /dev/nvidia* ===")
run('ls -l /dev/nvidia* 2>/dev/null || echo no_nvidia_devs')
c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
