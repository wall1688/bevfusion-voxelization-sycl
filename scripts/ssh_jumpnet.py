#!/usr/bin/env python3
# Check jump host network connectivity (no pull). Is it intranet-only?
import pexpect, sys, re, base64
JUMP_PW = '***REDACTED***'
fout = open('/tmp/jumpnet_dump.txt', 'w', encoding='utf-8')
def log(s):
    fout.write(s); fout.flush(); sys.stdout.write(s); sys.stdout.flush()
cmd = ('ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null '
       '-o ConnectTimeout=15 ***REDACTED***@***REDACTED***')
c = pexpect.spawn(cmd, timeout=90, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1: c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
log('[local] on jump (net check only)\n')

inner = r'''
set +e
echo "===== /etc/docker/daemon.json ====="
cat /etc/docker/daemon.json 2>/dev/null || echo "(no daemon.json or no read)"
echo "===== docker info Registry Mirrors ====="
docker info 2>/dev/null | grep -iA3 -E 'Registry Mirrors|Insecure Registries'
echo "===== env proxy ====="
env | grep -iE 'proxy' 
echo "===== ping/curl tests (3s timeout each) ====="
echo "-- dockerhub --"; curl -sS -m 3 -o /dev/null -w '%{http_code}\n' https://registry-1.docker.io/v2/ 2>&1
echo "-- daocloud mirror --"; curl -sS -m 5 -o /dev/null -w '%{http_code}\n' https://docker.m.daocloud.io/v2/ 2>&1
echo "-- desaysv --"; curl -sS -m 5 -o /dev/null -w '%{http_code}\n' https://docker.desaysv.com/v2/ 2>&1
echo "-- generic internet (baidu) --"; curl -sS -m 5 -o /dev/null -w '%{http_code}\n' https://www.baidu.com 2>&1
echo "===== existing images registries ====="
docker images 2>&1 | awk '{print $1}' | sort -u
echo "===== END ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZN_EXIT=$?")
c.expect(re.escape('ZN_EXIT=') + r'(\d+)', timeout=120)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] net-check done\n')
