#!/usr/bin/env python3
# Explore container intel/tfcc:bevfusion: find dense voxelizer source + CLI interface.
import pexpect, sys, re, base64
JUMP_PW = '***REDACTED***'
fout = open('/tmp/contexplore_dump.txt', 'w', encoding='utf-8')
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
log('[local] on intel host\n')

# docker images + explore container filesystem for voxelizer
inner = r'''
set +e
echo "===== docker images ====="
docker images 2>&1 | grep -iE 'tfcc|bevfusion|REPOSITORY' | head
echo "===== find voxelizer source in container (one-shot) ====="
docker run --rm intel/tfcc:bevfusion bash -c '
set +e
echo "--- repo root ---"
ls /work 2>/dev/null; ls /opt 2>/dev/null | head
echo "--- find voxelizer-ish files ---"
find / -type d \( -iname "*voxel*" -o -iname "*pointpillar*" \) 2>/dev/null | head -30
echo "--- find test_pointpillars binary ---"
find / -name "test_pointpillars*" 2>/dev/null | head
echo "--- find voxelization cu/cpp ---"
find / -iname "*voxel*.cu" -o -iname "*voxel*.cpp" 2>/dev/null | head -20
' 2>&1 | head -80
echo "===== END ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZC_EXIT=$?")
c.expect(re.escape('ZC_EXIT=') + r'(\d+)', timeout=300)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] done\n')
