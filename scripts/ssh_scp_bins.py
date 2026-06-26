#!/usr/bin/env python3
# Step 1: transfer the two real .bin point clouds to intel:/work/bevfusion_migration/data/
#   local --(scp password)--> jump --(scp -o BindAddress=***REDACTED***, key)--> intel
import pexpect, sys, re, hashlib, os

LOCAL_BINS = [
  '/home/V01/uid05044/uid05044/code/Lidar_AI_Solution-master/CUDA-CenterPoint/data/test/291e7331922541cea98122b607d24831.bin',
  '/home/V01/uid05044/uid05044/code/Lidar_AI_Solution-master/CUDA-CenterPoint/data/test/3615d82e7e8546fea5f181157f42e30b.bin',
]
JUMP_PW = '***REDACTED***'
fout = open('/tmp/scp_transfer_dump.txt', 'w', encoding='utf-8')
def log(s):
    fout.write(s); fout.flush(); sys.stdout.write(s); sys.stdout.flush()

local_md5 = {os.path.basename(p): hashlib.md5(open(p,'rb').read()).hexdigest() for p in LOCAL_BINS}
log(f'[local] local md5:\n'); [log(f'  {k}: {v}\n') for k,v in local_md5.items()]

# ---------- Phase A: scp local -> jump (password) ----------
log('\n[local] Phase A: scp local -> jump\n')
files = ' '.join(f"'{p}'" for p in LOCAL_BINS)
scp_cmd = (f'scp -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null '
           f'{files} ***REDACTED***@***REDACTED***:mig_data/')
c = pexpect.spawn(scp_cmd, timeout=300, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1:
    c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW)
c.logfile_read = fout
c.expect(pexpect.EOF, timeout=300)
c.logfile_read = None
log('[local] Phase A done\n')

# ---------- Phase B: ssh jump, then scp -> intel ----------
log('\n[local] Phase B: ssh jump -> scp -> intel\n')
cmd = 'ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null ***REDACTED***@***REDACTED***'
c = pexpect.spawn(cmd, timeout=120, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1:
    c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.logfile_read = fout
c.sendline('mkdir -p ~/mig_data; ls -la ~/mig_data/; echo LSA_DONE')
c.expect('LSA_DONE', timeout=20)

# mkdir data on intel via one-shot ssh
c.sendline("ssh -b ***REDACTED*** -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null ***REDACTED***@***REDACTED*** 'mkdir -p /work/bevfusion_migration/data && echo MKDIR_OK'; echo MK_RC=$?")
c.expect('MKDIR_OK', timeout=60)
c.expect('MK_RC=(\d+)', timeout=20); log(f'[local] intel mkdir exit={c.match.group(1)}\n')

# scp each file jump -> intel
for p in LOCAL_BINS:
    name = os.path.basename(p)
    c.sendline(f"scp -o BindAddress=***REDACTED*** -o StrictHostKeyChecking=no "
               f"-o UserKnownHostsFile=/dev/null ~/mig_data/{name} "
               f"***REDACTED***@***REDACTED***:/work/bevfusion_migration/data/ ; echo SCPRC_{name}=$?")
    c.expect(re.escape(f'SCPRC_{name}=') + r'(\d+)', timeout=180)
    log(f'[local] scp {name} -> intel exit={c.match.group(1)}\n')

# verify on intel: ls + md5 via one-shot ssh
c.sendline("ssh -b ***REDACTED*** -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null ***REDACTED***@***REDACTED*** "
           "'ls -la /work/bevfusion_migration/data/; "
           "for f in /work/bevfusion_migration/data/*.bin; do md5sum $f; done; echo VERIFY_DONE'")
c.expect('VERIFY_DONE', timeout=60)
log('\n[local] verify output captured above\n')

c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
fout.close()
log(f'\n[local] done, dump {os.path.getsize("/tmp/scp_transfer_dump.txt")}B\n')
