#!/usr/bin/env python3
# Diagnose: where is icpx / sycl compiler in the container, what is PATH after setvars.
import pexpect, sys, re, base64, os
JUMP_PW = '***REDACTED***'
fout = open('/tmp/diag_dump.txt', 'w', encoding='utf-8')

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
echo "SETVARS_EXIT=$?"
echo "===== which icpx / icx / clang++ ====="
which icpx icx clang++ clang 2>&1
echo "===== compiler bin dir ====="
ls /opt/intel/oneapi/compiler/latest/bin/ 2>&1 | head -40
echo "===== PATH ====="
echo "$PATH" | tr ':' '\n'
echo "===== find icpx anywhere ====="
find /opt/intel -name icpx -type f 2>/dev/null | head
echo "===== sycl-ls ====="
which sycl-ls 2>&1
sycl-ls 2>&1 | head -10
echo "===== END DIAG ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
docker_cmd = (
    'docker run --rm --device /dev/dri --group-add 992 --cap-add=SYS_ADMIN '
    '-e ONEAPI_DEVICE_SELECTOR=opencl:gpu -v /work/:/work/ '
    '--entrypoint /bin/bash intel/tfcc:bevfusion '
    f"-c 'echo {b64} | base64 -d | bash'"
)
c.logfile_read = fout
c.sendline(docker_cmd + ' ; echo ZDIAG_5512_EXIT=$?')
c.expect(re.escape('ZDIAG_5512_EXIT=') + r'(\d+)', timeout=300)
c.logfile_read = None
c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
fout.close()
print("done", os.path.getsize('/tmp/diag_dump.txt'))
