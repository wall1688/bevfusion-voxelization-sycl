#!/usr/bin/env python3
# A path retry: pull CUDA image with --progress=plain, log to file on jump, poll.
import pexpect, sys, re, base64, time
JUMP_PW = '***REDACTED***'
fout = open('/tmp/apull3_dump.txt', 'w', encoding='utf-8')
def log(s):
    fout.write(s); fout.flush(); sys.stdout.write(s); sys.stdout.flush()
cmd = ('ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15 ***REDACTED***@***REDACTED***')
c = pexpect.spawn(cmd, timeout=90, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1: c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
log('[local] on jump — A pull retry (plain progress, logged)\n')
# Run pull with plain progress, log to /tmp/cuda_pull.log, run detached so it survives.
inner = r'''
set +e
nohup docker pull docker.m.daocloud.io/nvidia/cuda:12.2.0-devel-ubuntu20.04 --quiet > /tmp/cuda_pull.log 2>&1 &
PULLPID=$!
echo "PULL_PID=$PULLPID"
# wait up to ~1100s, polling log
for i in $(seq 1 110); do
  if ! kill -0 $PULLPID 2>/dev/null; then echo "PULL_FINISHED after ${i}0s"; break; fi
  sleep 10
done
echo "===== pull log tail ====="
tail -15 /tmp/cuda_pull.log 2>&1
echo "PULL_EXIT_CODE=$(wait $PULLPID 2>/dev/null; echo $?)"
echo "===== images ====="
docker images 2>&1 | grep -iE 'cuda|REPOSITORY' | head -5
echo "===== quick GPU test ====="
docker run --rm --gpus all docker.m.daocloud.io/nvidia/cuda:12.2.0-devel-ubuntu20.04 bash -c 'nvcc --version | tail -1; nvidia-smi -L' 2>&1 | head -5
echo "===== END ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZA3_EXIT=$?")
c.expect(re.escape('ZA3_EXIT=') + r'(\d+)', timeout=1200)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] A-pull3 done\n')
