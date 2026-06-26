#!/usr/bin/env python3
import pexpect, sys, re, base64
JUMP_PW = '***REDACTED***'
fout = open('/tmp/contcpp_dump.txt', 'w', encoding='utf-8')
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
log('[local] on intel (find dense .cpp + deps)\n')
inner = r'''
set +e
echo "########## FIND voxelizer.cpp ##########"
docker run --rm --entrypoint /bin/bash intel/tfcc:bevfusion -c 'find /home/tfcc/bevfusion/src -name "voxelizer*.cpp" 2>/dev/null; echo ---; find /home/tfcc/bevfusion/src/pointpillars -type f 2>/dev/null' 2>&1
echo "########## END_FIND ##########"
echo "########## voxelizer.cpp includes + size ##########"
docker run --rm --entrypoint /bin/bash intel/tfcc:bevfusion -c 'f=$(find /home/tfcc/bevfusion/src -name "voxelizer.cpp" -path "*pointpillars*" | head -1); echo "FILE=$f"; wc -l $f; echo "---includes---"; grep -nE "#include" $f' 2>&1
echo "########## END_INC ##########"
echo "########## common/voxelizer_utils.hpp includes ##########"
docker run --rm --entrypoint /bin/bash intel/tfcc:bevfusion -c 'grep -nE "#include" /home/tfcc/bevfusion/src/common/voxelizer_utils.hpp 2>/dev/null; echo ---head---; head -30 /home/tfcc/bevfusion/src/common/voxelizer_utils.hpp' 2>&1
echo "########## END_UTIL ##########"
echo "===== DONE ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZCC_EXIT=$?")
c.expect(re.escape('ZCC_EXIT=') + r'(\d+)', timeout=300)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] done\n')
