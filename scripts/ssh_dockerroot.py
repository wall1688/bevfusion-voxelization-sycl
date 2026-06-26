#!/usr/bin/env python3
import pexpect, sys, re, base64
JUMP_PW = '***REDACTED***'
fout = open('/tmp/dockerroot_dump.txt', 'w', encoding='utf-8')
def log(s):
    fout.write(s); fout.flush(); sys.stdout.write(s); sys.stdout.flush()
cmd = ('ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null '
       '-o ConnectTimeout=15 ***REDACTED***@***REDACTED***')
c = pexpect.spawn(cmd, timeout=90, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1: c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
inner = r'''
set +e
echo "===== docker info: root dir + storage driver ====="
docker info 2>/dev/null | grep -iE 'Docker Root Dir|Storage Driver|Total Memory|Server Version'
echo "===== df -h (docker root + home) ====="
docker info 2>/dev/null | grep -i 'Docker Root Dir'
df -h /var/lib/docker 2>/dev/null
df -h ~ 2>/dev/null
df -h / 2>/dev/null
echo "===== docker root dir actual contents ====="
ls -la /var/lib/docker/ 2>&1 | head
echo "===== current docker disk usage ====="
docker system df 2>&1
echo "===== END ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZDR_EXIT=$?")
c.expect(re.escape('ZDR_EXIT=') + r'(\d+)', timeout=90)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
