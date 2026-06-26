#!/usr/bin/env python3
# Transfer 4 synthetic .bin to intel lidar_voxelization/test/ via jump.
import pexpect, sys, re, hashlib, os
LOCAL_BINS = [f'/tmp/migration_src/lidar_voxelization/test/synth_{N}.bin' for N in [50000,100000,500000,1000000]]
JUMP_PW = '***REDACTED***'
fout = open('/tmp/scp_synth_dump.txt', 'w', encoding='utf-8')
def log(s):
    fout.write(s); fout.flush(); sys.stdout.write(s); sys.stdout.flush()
local_md5 = {os.path.basename(p): hashlib.md5(open(p,'rb').read()).hexdigest() for p in LOCAL_BINS}
log('[local] md5:\n'); [log(f'  {k}: {v}\n') for k,v in local_md5.items()]
SSH_OPTS = '-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null'

def ssh_jump_oneshot(inline_cmd, timeout=60):
    c = pexpect.spawn(f'ssh {SSH_OPTS} ***REDACTED***@***REDACTED*** {repr(inline_cmd)}', timeout=timeout, encoding='utf-8')
    i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
    if i == 1: c.sendline('yes'); c.expect('password:')
    c.sendline(JUMP_PW); c.logfile_read = fout; c.expect(pexpect.EOF, timeout=timeout); c.logfile_read=None

log('\n[local] 1) mkdir mig_data on jump\n')
ssh_jump_oneshot('mkdir -p ~/mig_data && echo MKJUMP_OK')

log('\n[local] 2) scp local -> jump\n')
files = ' '.join(f"'{p}'" for p in LOCAL_BINS)
c = pexpect.spawn(f'scp {SSH_OPTS} {files} ***REDACTED***@***REDACTED***:mig_data/', timeout=300, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1: c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW); c.logfile_read=fout; c.expect(pexpect.EOF, timeout=300); c.logfile_read=None
log('[local] scp to jump done\n')

log('\n[local] 3) jump -> intel + verify\n')
c = pexpect.spawn(f'ssh {SSH_OPTS} ***REDACTED***@***REDACTED***', timeout=120, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1: c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW); c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30); c.logfile_read=fout
for p in LOCAL_BINS:
    name = os.path.basename(p)
    c.sendline(f"scp -o BindAddress=***REDACTED*** -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null "
               f"~/mig_data/{name} ***REDACTED***@***REDACTED***:/work/bevfusion_migration/lidar_voxelization/test/ ; echo SCPRC_{name}=$?")
    c.expect(re.escape(f'SCPRC_{name}=') + r'(\d+)', timeout=300)
    log(f'[local] scp {name} -> intel exit={c.match.group(1)}\n')
c.sendline("ssh -b ***REDACTED*** -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null ***REDACTED***@***REDACTED*** "
           "'cd /work/bevfusion_migration/lidar_voxelization/test && md5sum synth_*.bin && echo VERIFY_DONE'")
c.expect('VERIFY_DONE', timeout=60)
log('\n[local] verify captured\n')
try:
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] done\n')
