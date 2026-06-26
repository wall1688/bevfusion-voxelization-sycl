#!/usr/bin/env python3
# A path: check jump docker mirrors, pull CUDA devel image (background), report.
import pexpect, sys, re, base64
JUMP_PW = '***REDACTED***'
fout = open('/tmp/apull_dump.txt', 'w', encoding='utf-8')
def log(s):
    fout.write(s); fout.flush(); sys.stdout.write(s); sys.stdout.flush()
cmd = ('ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null '
       '-o ConnectTimeout=15 ***REDACTED***@***REDACTED***')
c = pexpect.spawn(cmd, timeout=90, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1: c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
log('[local] on jump (A path)\n')

inner = r'''
set +e
echo "===== docker daemon.json mirrors ====="
cat /etc/docker/daemon.json 2>/dev/null
echo "===== docker info registries ====="
docker info 2>/dev/null | grep -iE 'registry|mirror|proxy' 
echo "===== test reach nvidia/cuda via daocloud mirror ====="
docker pull docker.m.daocloud.io/nvidia/cuda:12.2.0-devel-ubuntu20.04 2>&1 | tail -25
echo "PULL_RC=${PIPESTATUS[0]}"
echo "===== verify image ====="
docker images 2>&1 | grep -iE 'cuda|REPOSITORY'
echo "===== nvidia-smi in container quick test ====="
docker run --rm --gpus all docker.m.daocloud.io/nvidia/cuda:12.2.0-devel-ubuntu20.04 nvidia-smi -L 2>&1 | head -5
echo "===== END ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZA_EXIT=$?")
c.expect(re.escape('ZA_EXIT=') + r'(\d+)', timeout=900)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] A-pull done\n')
