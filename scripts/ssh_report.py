#!/usr/bin/env python3
# Transfer PERFORMANCE_REPORT.md to intel work dir.
import pexpect, sys, re, base64, hashlib, os
JUMP_PW = '***REDACTED***'
MIG = '/tmp/migration_src'; DEST = '/work/bevfusion_migration'
rel = 'PERFORMANCE_REPORT.md'
fout = open('/tmp/report_xfer.txt','w',encoding='utf-8')
def log(s):
    fout.write(s); fout.flush(); sys.stdout.write(s); sys.stdout.flush()
c = pexpect.spawn('ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15 ***REDACTED***@***REDACTED***', timeout=90, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1: c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('./connect_***REDACTED***.sh')
c.expect(['***REDACTED***', pexpect.TIMEOUT], timeout=60)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('echo INTEL_READY'); c.expect('INTEL_READY', timeout=20)
data = open(os.path.join(MIG, rel),'rb').read()
local_md5 = hashlib.md5(data).hexdigest()
b64 = base64.b64encode(data).decode()
chunks = [b64[i:i+1500] for i in range(0,len(b64),1500)]
c.sendline('rm -f /tmp/mig.b64; echo RMK'); c.expect('RMK', timeout=10)
for idx,ch in enumerate(chunks):
    c.sendline(f'printf %s {ch} >> /tmp/mig.b64; echo CK{idx}')
    c.expect(re.escape(f'CK{idx}')+r'\r?\n', timeout=20)
c.sendline(f'base64 -d /tmp/mig.b64 > {DEST}/{rel}; echo MD5V=$(md5sum {DEST}/{rel}|cut -d" " -f1); rm -f /tmp/mig.b64; echo ENDFILE')
c.expect('MD5V=([0-9a-f]{32})', timeout=20); c.expect('ENDFILE', timeout=15)
c.sendline(f'ls -l {DEST}/{rel}; echo LSLIST'); c.expect('LSLIST', timeout=15)
log(f'[local] report local_md5={local_md5}\n')
try:
    c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
log('\n[local] done\n'); fout.close()
