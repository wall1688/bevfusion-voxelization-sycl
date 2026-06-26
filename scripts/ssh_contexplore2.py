#!/usr/bin/env python3
# B path: verify docker on intel works now, explore intel/tfcc:bevfusion dense voxelizer.
import pexpect, sys, re, base64
JUMP_PW = '***REDACTED***'
fout = open('/tmp/contexplore2_dump.txt', 'w', encoding='utf-8')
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
log('[local] on intel host (B path)\n')

inner = r'''
set +e
echo "===== docker on intel: ps + images ====="
docker ps 2>&1 | head -3
docker images 2>&1 | grep -iE 'tfcc|bevfusion|REPOSITORY' | head
echo "===== explore intel/tfcc:bevfusion voxelizer ====="
docker run --rm --device /dev/dri intel/tfcc:bevfusion bash -c '
set +e
echo "--- repo / source roots ---"
ls /work 2>/dev/null; ls /opt 2>/dev/null | head -20
echo "--- find voxelizer/pointpillars dirs ---"
find / -maxdepth 6 -type d \( -iname "*voxel*" -o -iname "*pointpillar*" -o -iname "*bevfusion*" \) 2>/dev/null | grep -v proc | head -30
echo "--- find test_pointpillars / voxelization source ---"
find / -maxdepth 7 \( -name "test_pointpillars*" -o -iname "voxelization*.cpp" -o -iname "voxelization*.cu" -o -iname "*voxel*.hpp" \) 2>/dev/null | grep -v proc | head -30
echo "--- find main.cpp / CMakeLists referencing voxel ---"
find / -maxdepth 7 -name "CMakeLists.txt" 2>/dev/null | xargs grep -l -i voxel 2>/dev/null | grep -v proc | head
' 2>&1 | head -90
echo "===== END ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZC_EXIT=$?")
c.expect(re.escape('ZC_EXIT=') + r'(\d+)', timeout=400)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] B-explore done\n')
