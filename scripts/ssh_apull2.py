#!/usr/bin/env python3
# A path: pull CUDA devel image via daocloud mirror (reachable). Background, long.
import pexpect, sys, re, base64
JUMP_PW = '***REDACTED***'
fout = open('/tmp/apull2_dump.txt', 'w', encoding='utf-8')
def log(s):
    fout.write(s); fout.flush(); sys.stdout.write(s); sys.stdout.flush()
cmd = ('ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null '
       '-o ConnectTimeout=15 ***REDACTED***@***REDACTED***')
c = pexpect.spawn(cmd, timeout=90, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1: c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
log('[local] on jump — pulling CUDA image via daocloud\n')

inner = r'''
set +e
echo "===== PULL nvidia/cuda:12.2.0-devel-ubuntu20.04 (daocloud) ====="
docker pull docker.m.daocloud.io/nvidia/cuda:12.2.0-devel-ubuntu20.04 2>&1 | tail -30
echo "PULL_RC=${PIPESTATUS[0]}"
echo "===== images ====="
docker images 2>&1 | grep -iE 'cuda|REPOSITORY'
echo "===== quick GPU test in container ====="
docker run --rm --gpus all docker.m.daocloud.io/nvidia/cuda:12.2.0-devel-ubuntu20.04 bash -c 'nvcc --version | tail -2; nvidia-smi -L' 2>&1 | head -10
echo "===== END ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZA_EXIT=$?")
c.expect(re.escape('ZA_EXIT=') + r'(\d+)', timeout=1200)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] A-pull done\n')
