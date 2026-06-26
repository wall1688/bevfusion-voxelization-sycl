#!/usr/bin/env python3
import pexpect, sys, re, base64
JUMP_PW = '***REDACTED***'
fout = open('/tmp/contread_dump.txt', 'w', encoding='utf-8')
def log(s):
    fout.write(s); fout.flush(); sys.stdout.write(s); sys.stdout.flush()
cmd = ('ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null '
       '-o ConnectTimeout=15 ***REDACTED***@***REDACTED***')
c = pexpect.spawn(cmd, timeout=90, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1: c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('./connect_***REDACTED***.sh')
c.expect(['***REDACTED***', pexpect.TIMEOUT], timeout=60)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('echo INTEL_READY'); c.expect('INTEL_READY', timeout=20)
log('[local] on intel (read container sources)\n')

inner = r'''
set +e
echo "########## test_pointpillars_voxelizer.cpp ##########"
docker run --rm --entrypoint /bin/bash intel/tfcc:bevfusion -c 'cat /home/tfcc/bevfusion/test/test_pointpillars_voxelizer.cpp' 2>&1
echo "########## END_TEST_CPP ##########"
echo "########## voxelizer_sycl.hpp (head 120) ##########"
docker run --rm --entrypoint /bin/bash intel/tfcc:bevfusion -c 'head -120 /home/tfcc/bevfusion/src/bevfusion_unified/voxelizer_sycl.hpp' 2>&1
echo "########## END_SYCL_HPP ##########"
echo "########## test binary --help / synthetic ##########"
docker run --rm --entrypoint /bin/bash intel/tfcc:bevfusion -c 'cd /home/tfcc/bevfusion/build && ls -l test_pointpillars_voxelizer && ./test_pointpillars_voxelizer --help 2>&1 | head -20; echo "---synthetic---"; ./test_pointpillars_voxelizer --synthetic 2>&1 | head -20' 2>&1
echo "########## END_BIN ##########"
echo "===== DONE ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZCR_EXIT=$?")
c.expect(re.escape('ZCR_EXIT=') + r'(\d+)', timeout=300)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] done\n')
