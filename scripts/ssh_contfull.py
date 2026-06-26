#!/usr/bin/env python3
import pexpect, sys, re, base64
JUMP_PW = '***REDACTED***'
fout = open('/tmp/contfull_dump.txt', 'w', encoding='utf-8')
def log(s):
    fout.write(s); fout.flush(); sys.stdout.write(s); sys.stdout.flush()
cmd = ('ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15 ***REDACTED***@***REDACTED***')
c = pexpect.spawn(cmd, timeout=90, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1: c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('./connect_***REDACTED***.sh')
c.expect(['***REDACTED***', pexpect.TIMEOUT], timeout=60)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('echo INTEL_READY'); c.expect('INTEL_READY', timeout=20)
log('[local] on intel (full dense source)\n')
inner = r'''
set +e
echo "########## POINTPILLARS_VOXELIZER_CPP_START ##########"
docker run --rm --entrypoint /bin/bash intel/tfcc:bevfusion -c 'cat /home/tfcc/bevfusion/src/pointpillars/voxelizer.cpp'
echo "########## POINTPILLARS_VOXELIZER_CPP_END ##########"
echo "########## VOXELIZER_UTILS_HPP_START ##########"
docker run --rm --entrypoint /bin/bash intel/tfcc:bevfusion -c 'cat /home/tfcc/bevfusion/src/common/voxelizer_utils.hpp'
echo "########## VOXELIZER_UTILS_HPP_END ##########"
echo "===== DONE ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZCF_EXIT=$?")
c.expect(re.escape('ZCF_EXIT=') + r'(\d+)', timeout=300)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] done\n')
