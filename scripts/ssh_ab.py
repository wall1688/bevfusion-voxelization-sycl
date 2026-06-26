#!/usr/bin/env python3
# Controlled A/B: build opt3 and opt4 relaxed profile binaries, alternate runs in one session.
import pexpect, sys, re, base64, hashlib, os
JUMP_PW = '***REDACTED***'
DEST = '/work/bevfusion_migration'
# opt3 snapshot voxelizer.cpp (local) — opt4 is already on intel as the current voxelizer.cpp
OPT3_LOCAL = '/tmp/migration_snapshots/opt3_nomemset_2026-06-25/lidar_voxelization/voxelizer.cpp'
fout = open('/tmp/ab_dump.txt', 'w', encoding='utf-8')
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

# transfer opt3 voxelizer.cpp to /tmp/vox_opt3.cpp on intel
data = open(OPT3_LOCAL, 'rb').read()
local_md5 = hashlib.md5(data).hexdigest()
b64 = base64.b64encode(data).decode()
chunks = [b64[i:i+1500] for i in range(0, len(b64), 1500)]
c.sendline('rm -f /tmp/mig.b64; echo RMK'); c.expect('RMK', timeout=10)
for idx, ch in enumerate(chunks):
    c.sendline(f'printf %s {ch} >> /tmp/mig.b64; echo CK{idx}')
    c.expect(re.escape(f'CK{idx}') + r'\r?\n', timeout=20)
c.sendline('base64 -d /tmp/mig.b64 > /tmp/vox_opt3.cpp; echo MD5V=$(md5sum /tmp/vox_opt3.cpp|cut -d" " -f1); rm -f /tmp/mig.b64; echo ENDFILE')
c.expect('MD5V=([0-9a-f]{32})', timeout=20); c.expect('ENDFILE', timeout=15)
log(f'[local] opt3 voxelizer.cpp local_md5={local_md5}\n')

inner = r'''
set +e
cd /work/bevfusion_migration
# opt4 = current voxelizer.cpp (already on intel). copy both to /tmp.
cp lidar_voxelization/voxelizer.cpp /tmp/vox_opt4.cpp
COMMON=(-fsycl -std=c++17 -O2 -g -I . -ffp-model=precise -fno-fast-math -fimf-precision=high -DVOX_RELAXED_ATOMICS)
echo "===== compile opt3 + opt4 profile binaries ====="
icpx "${COMMON[@]}" /tmp/vox_opt3.cpp lidar_voxelization/test/test_voxelizer_profile.cpp -o /tmp/prof_o3rel 2>&1 | tail -3
echo "O3_RC=$?"
icpx "${COMMON[@]}" /tmp/vox_opt4.cpp lidar_voxelization/test/test_voxelizer_profile.cpp -o /tmp/prof_o4rel 2>&1 | tail -3
echo "O4_RC=$?"
ls -l /tmp/prof_o3rel /tmp/prof_o4rel

B=291e7331922541cea98122b607d24831
echo "===== ALTERNATING A/B on $B (3 rounds each, 20 runs/round) ====="
for round in 1 2 3; do
  echo "----- round $round OPT3 -----"
  ONEAPI_DEVICE_SELECTOR=opencl:gpu VOX_PROFILE=1 /tmp/prof_o3rel lidar_voxelization/test/$B.bin 20 XYZ 2>&1 | grep -E 'build_hash_table|voxelization |reduce_mean|kernel sum|wall '
  echo "----- round $round OPT4 -----"
  ONEAPI_DEVICE_SELECTOR=opencl:gpu VOX_PROFILE=1 /tmp/prof_o4rel lidar_voxelization/test/$B.bin 20 XYZ 2>&1 | grep -E 'build_hash_table|voxelization |reduce_mean|kernel sum|wall '
done
echo "===== END ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZAB_EXIT=$?")
c.expect(re.escape('ZAB_EXIT=') + r'(\d+)', timeout=900)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
log('\n[local] done\n')
fout.close()
