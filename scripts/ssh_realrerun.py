#!/usr/bin/env python3
# Re-transfer fixed test_voxelizer_real.cpp, rebuild, rerun real-data test.
import pexpect, sys, re, base64, hashlib, os
JUMP_PW = '***REDACTED***'
MIG = '/tmp/migration_src'
DEST = '/work/bevfusion_migration'
TARGET = 'build.sh'
fout = open('/tmp/realrerun_dump.txt', 'w', encoding='utf-8')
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

# transfer the fixed file
data = open(os.path.join(MIG, TARGET), 'rb').read()
local_md5 = hashlib.md5(data).hexdigest()
b64 = base64.b64encode(data).decode()
chunks = [b64[i:i+1500] for i in range(0, len(b64), 1500)]
c.sendline('rm -f /tmp/mig.b64; echo RMK'); c.expect('RMK', timeout=10)
for idx, ch in enumerate(chunks):
    c.sendline(f'printf %s {ch} >> /tmp/mig.b64; echo CK{idx}')
    c.expect(re.escape(f'CK{idx}') + r'\r?\n', timeout=20)
c.sendline(f'base64 -d /tmp/mig.b64 > {DEST}/{TARGET}; echo DECODE=$?; '
           f'echo MD5V=$(md5sum {DEST}/{TARGET} | cut -d" " -f1); rm -f /tmp/mig.b64; echo ENDFILE')
c.expect('DECODE=(\d+)', timeout=20); dec = c.match.group(1)
c.expect('MD5V=([0-9a-f]{32})', timeout=20); rm = c.match.group(1)
c.expect('ENDFILE', timeout=15)
log(f'[local] {TARGET}: {"OK" if (dec=="0" and rm==local_md5) else "BAD"} ({local_md5}/{rm})\n')

# rebuild + run real test on both bins
inner = r'''
set +e
cd /work/bevfusion_migration
echo "===== BUILD ====="
bash build.sh 2>&1 | tail -6
echo "BUILD_RC=${PIPESTATUS[0]}"
for b in 291e7331922541cea98122b607d24831 3615d82e7e8546fea5f181157f42e30b; do
  echo "===== RUN real test $b ====="
  ONEAPI_DEVICE_SELECTOR=opencl:gpu ./test_voxelizer_real lidar_voxelization/test/$b.bin 2>&1
  echo "RC=$?"
done
echo "===== END ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZRR_EXIT=$?")
c.expect(re.escape('ZRR_EXIT=') + r'(\d+)', timeout=600)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] done, dump {os.path.getsize("/tmp/realrerun_dump.txt")}B\n')
