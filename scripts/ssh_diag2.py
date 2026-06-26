#!/usr/bin/env python3
# Find the real SYCL compiler in the container.
import pexpect, sys, re, base64, os
JUMP_PW = '***REDACTED***'
fout = open('/tmp/diag2_dump.txt', 'w', encoding='utf-8')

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

inner = r'''
set +e
source /opt/intel/oneapi/setvars.sh > /tmp/sv.log 2>&1
echo "===== compiler 2025.3 bin full listing ====="
ls -la /opt/intel/oneapi/compiler/2025.3/bin/ 2>&1
echo "===== latest symlink? ====="
ls -la /opt/intel/oneapi/compiler/latest 2>&1
echo "===== search icpx / icx / clang++ / sycl-ls anywhere ====="
find / -name 'icpx' 2>/dev/null | head
find / -name 'icx' 2>/dev/null | head
find / -name 'clang++' 2>/dev/null | head
find / -name 'sycl-ls' 2>/dev/null | head
echo "===== how was /home/tfcc/bevfusion built? ====="
ls -la /home/tfcc/bevfusion/ 2>&1
ls -la /home/tfcc/bevfusion/build/ 2>&1 | head -30
echo "--- CMakeCache compiler lines ---"
grep -iE 'CMAKE_(CXX|C)_COMPILER|FSYCL|SYCL' /home/tfcc/bevfusion/build/CMakeCache.txt 2>/dev/null | head -20
echo "--- any build.sh / compile script in bevfusion ---"
find /home/tfcc/bevfusion -maxdepth 2 -name '*.sh' 2>/dev/null
echo "===== how were vector-add built? check for compile script in /work ====="
ls -la /work/bevfusion_migration/*.sh 2>&1
grep -riE 'icpx|icx|clang|fsycl' /work/bevfusion_migration/*.cpp /work/bevfusion_migration/*.sh 2>/dev/null | head
echo "===== file type of an existing SYCL exe ====="
file /work/bevfusion_migration/vector-add-usm 2>&1
echo "===== END DIAG2 ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
docker_cmd = (
    'docker run --rm --device /dev/dri --group-add 992 --cap-add=SYS_ADMIN '
    '-e ONEAPI_DEVICE_SELECTOR=opencl:gpu -v /work/:/work/ '
    '--entrypoint /bin/bash intel/tfcc:bevfusion '
    f"-c 'echo {b64} | base64 -d | bash'"
)
c.logfile_read = fout
c.sendline(docker_cmd + ' ; echo ZDIAG2_6610_EXIT=$?')
c.expect(re.escape('ZDIAG2_6610_EXIT=') + r'(\d+)', timeout=300)
c.logfile_read = None
c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
fout.close()
print("done", os.path.getsize('/tmp/diag2_dump.txt'))
