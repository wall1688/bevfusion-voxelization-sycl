#!/usr/bin/env python3
# Compile ON THE HOST (icpx is in PATH via ~/.bashrc) and try running on the host.
import pexpect, sys, re, os, base64
JUMP_PW = '***REDACTED***'
fout = open('/tmp/hostbuild_dump.txt', 'w', encoding='utf-8')

cmd = ('ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null '
       '-o ConnectTimeout=15 ***REDACTED***@***REDACTED***')
c = pexpect.spawn(cmd, timeout=90, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1:
    c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('./connect_***REDACTED***.sh')
c.expect(['***REDACTED***', pexpect.TIMEOUT], timeout=60)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('echo INTEL_READY'); c.expect('INTEL_READY', timeout=20)

def hostrun(script, marker, timeout=400):
    b64 = base64.b64encode(script.encode()).decode()
    c.logfile_read = fout
    c.sendline(f"echo {b64} | base64 -d | bash ; echo {marker}_EXIT=$?")
    c.expect(re.escape(marker) + r'_EXIT=(\d+)', timeout=timeout)
    c.logfile_read = None

hostrun(r'''
set +e
echo "===== icpx --version ====="
icpx --version 2>&1 | head -4
echo "===== sycl-ls (host GPU visibility) ====="
ONEAPI_DEVICE_SELECTOR=opencl:gpu sycl-ls 2>&1 | head -20
echo "===== BUILD on host ====="
cd /work/bevfusion_migration
bash build.sh 2>&1
echo "BUILD_RC=$?"
ls -l test_voxelizer 2>&1
echo "===== RUN on host ====="
ONEAPI_DEVICE_SELECTOR=opencl:gpu ./test_voxelizer 2>&1
echo "RUN_RC=$?"
echo "===== END HOSTBUILD ====="
''', 'ZHB')

c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
fout.close()
print("done", os.path.getsize('/tmp/hostbuild_dump.txt'))
