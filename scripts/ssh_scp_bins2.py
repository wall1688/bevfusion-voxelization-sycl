#!/usr/bin/env python3
# Step 1 (fixed): transfer two real .bin point clouds to intel:/work/bevfusion_migration/data/
#   1) ssh jump: mkdir ~/mig_data          (password)
#   2) scp local -> jump:~/mig_data/       (password, dir now exists)
#   3) ssh jump -> scp -> intel (BindAddress) + md5 verify
import pexpect, sys, re, hashlib, os

LOCAL_BINS = [
  '/home/V01/uid05044/uid05044/code/Lidar_AI_Solution-master/CUDA-CenterPoint/data/test/291e7331922541cea98122b607d24831.bin',
  '/home/V01/uid05044/uid05044/code/Lidar_AI_Solution-master/CUDA-CenterPoint/data/test/3615d82e7e8546fea5f181157f42e30b.bin',
]
JUMP_PW = '***REDACTED***'
fout = open('/tmp/scp_transfer_dump2.txt', 'w', encoding='utf-8')
def log(s):
    fout.write(s); fout.flush(); sys.stdout.write(s); sys.stdout.flush()

local_md5 = {os.path.basename(p): hashlib.md5(open(p,'rb').read()).hexdigest() for p in LOCAL_BINS}
log('[local] local md5:\n'); [log(f'  {k}: {v}\n') for k,v in local_md5.items()]

SSH_OPTS = '-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null'

def ssh_jump_oneshot(inline_cmd, timeout=60):
    """Run a single command on jump via one-shot ssh (password)."""
    c = pexpect.spawn(f'ssh {SSH_OPTS} ***REDACTED***@***REDACTED*** {repr(inline_cmd)}',
                      timeout=timeout, encoding='utf-8')
    i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
    if i == 1: c.sendline('yes'); c.expect('password:')
    c.sendline(JUMP_PW)
    c.logfile_read = fout
    c.expect(pexpect.EOF, timeout=timeout)
    c.logfile_read = None

# ---- 1) mkdir mig_data on jump ----
log('\n[local] 1) mkdir mig_data on jump\n')
ssh_jump_oneshot('mkdir -p ~/mig_data && echo MKJUMP_OK')

# ---- 2) scp local -> jump:~/mig_data/ ----
log('\n[local] 2) scp local -> jump\n')
files = ' '.join(f"'{p}'" for p in LOCAL_BINS)
c = pexpect.spawn(f'scp {SSH_OPTS} {files} ***REDACTED***@***REDACTED***:mig_data/',
                  timeout=300, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1: c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW)
c.logfile_read = fout
c.expect(pexpect.EOF, timeout=300)
c.logfile_read = None
log('[local] scp to jump done\n')

# ---- 3) ssh jump, scp -> intel, verify ----
log('\n[local] 3) ssh jump -> scp -> intel + verify\n')
c = pexpect.spawn(f'ssh {SSH_OPTS} ***REDACTED***@***REDACTED***', timeout=120, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1: c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.logfile_read = fout
c.sendline('ls -la ~/mig_data/; echo LSJUMP_DONE')
c.expect('LSJUMP_DONE', timeout=20)

# mkdir target test/ dir on intel via one-shot ssh
c.sendline("ssh -b ***REDACTED*** -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null ***REDACTED***@***REDACTED*** "
           "'mkdir -p /work/bevfusion_migration/lidar_voxelization/test && echo MKDIR_OK'; echo MK_RC=$?")
c.expect('MKDIR_OK', timeout=60)
c.expect('MK_RC=(\d+)', timeout=20); log(f'[local] intel mkdir exit={c.match.group(1)}\n')

# scp each file jump -> intel
for p in LOCAL_BINS:
    name = os.path.basename(p)
    c.sendline(f"scp -o BindAddress=***REDACTED*** -o StrictHostKeyChecking=no "
               f"-o UserKnownHostsFile=/dev/null ~/mig_data/{name} "
               f"***REDACTED***@***REDACTED***:/work/bevfusion_migration/lidar_voxelization/test/ ; echo SCPRC_{name}=$?")
    c.expect(re.escape(f'SCPRC_{name}=') + r'(\d+)', timeout=300)
    log(f'[local] scp {name} -> intel exit={c.match.group(1)}\n')

# verify on intel
c.sendline("ssh -b ***REDACTED*** -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null ***REDACTED***@***REDACTED*** "
           "'ls -la /work/bevfusion_migration/lidar_voxelization/test/; "
           "md5sum /work/bevfusion_migration/lidar_voxelization/test/*.bin; echo VERIFY_DONE'")
c.expect('VERIFY_DONE', timeout=60)
log('\n[local] verify captured above\n')
try:
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] done, dump {os.path.getsize("/tmp/scp_transfer_dump2.txt")}B\n')
