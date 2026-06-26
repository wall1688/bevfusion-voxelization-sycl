#!/usr/bin/env python3
# Check the Intel HOST (outside docker) for an icpx compiler and available docker images.
import pexpect, sys, re, os
JUMP_PW = '***REDACTED***'
fout = open('/tmp/diag4_dump.txt', 'w', encoding='utf-8')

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

# Run directly ON THE HOST (no docker), capture output.
def hostrun(script, marker, timeout=120):
    c.logfile_read = fout
    c.sendline(script + f' ; echo {marker}_EXIT=$?')
    c.expect(re.escape(marker) + r'_EXIT=(\d+)', timeout=timeout)
    c.logfile_read = None

hostrun(r'''
echo "===== HOST: which icpx / icx / clang++ / sycl-ls ====="
which icpx icx clang++ sycl-ls 2>&1
echo "===== HOST: /opt/intel ====="
ls /opt/intel 2>&1
ls /opt/intel/oneapi 2>&1 | head
echo "===== HOST: find icpx on host ====="
find /opt/intel /usr -name icpx 2>/dev/null | head
echo "===== HOST: icpx --version if setvars ====="
if [ -f /opt/intel/oneapi/setvars.sh ]; then
  set +u; source /opt/intel/oneapi/setvars.sh >/tmp/sv.log 2>&1; set -u
  which icpx; icpx --version 2>&1 | head -3
fi
echo "===== HOST: docker images ====="
docker images 2>&1 | head -30
echo "===== HOST: docker ps -a ====="
docker ps -a 2>&1 | head -20
echo "===== END DIAG4 ====="
''', 'ZDIAG4')

c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
fout.close()
print("done", os.path.getsize('/tmp/diag4_dump.txt'))
