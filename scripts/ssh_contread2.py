#!/usr/bin/env python3
import pexpect, sys, re, base64
JUMP_PW = '***REDACTED***'
fout = open('/tmp/contread2_dump.txt', 'w', encoding='utf-8')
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
log('[local] on intel (read dense deps)\n')
inner = r'''
set +e
echo "########## pointpillars/voxelizer.hpp ##########"
docker run --rm --entrypoint /bin/bash intel/tfcc:bevfusion -c 'cat /home/tfcc/bevfusion/src/pointpillars/voxelizer.hpp' 2>&1
echo "########## END_PP_HPP ##########"
echo "########## bevfusion_unified_configs.hpp ##########"
docker run --rm --entrypoint /bin/bash intel/tfcc:bevfusion -c 'cat /home/tfcc/bevfusion/src/bevfusion_unified/bevfusion_unified_configs.hpp 2>/dev/null | head -80' 2>&1
echo "########## END_CFG ##########"
echo "########## tree of src + test_utils ##########"
docker run --rm --entrypoint /bin/bash intel/tfcc:bevfusion -c 'find /home/tfcc/bevfusion/src /home/tfcc/bevfusion/test -maxdepth 3 -name "*.hpp" -o -name "*.h" 2>/dev/null | head -40; echo ---; ls /home/tfcc/bevfusion/test/' 2>&1
echo "########## END_TREE ##########"
echo "===== DONE ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZCR2_EXIT=$?")
c.expect(re.escape('ZCR2_EXIT=') + r'(\d+)', timeout=300)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] done\n')
