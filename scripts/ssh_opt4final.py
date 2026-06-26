#!/usr/bin/env python3
# Final clean opt4 profile across all clouds (GPU warm). Run-only, no transfer.
import pexpect, sys, re, base64, os
JUMP_PW = '***REDACTED***'
fout = open('/tmp/opt4_final.txt', 'w', encoding='utf-8')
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

inner = r'''
set +e
cd /work/bevfusion_migration
# warm the GPU first
ONEAPI_DEVICE_SELECTOR=opencl:gpu VOX_PROFILE=1 ./test_voxelizer_profile_relaxed lidar_voxelization/test/291e7331922541cea98122b607d24831.bin 20 XYZ >/dev/null 2>&1
for b in 291e7331922541cea98122b607d24831 3615d82e7e8546fea5f181157f42e30b synth_50000 synth_100000; do
  echo "===== opt4 $b ====="
  ONEAPI_DEVICE_SELECTOR=opencl:gpu VOX_PROFILE=1 ./test_voxelizer_profile_relaxed lidar_voxelization/test/$b.bin 20 XYZ 2>&1 | grep -E 'loaded|voxels produced|build_hash|voxelization |reduce_mean|kernel sum|wall |overhead|throughput'
done
echo "===== END ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZFIN_EXIT=$?")
c.expect(re.escape('ZFIN_EXIT=') + r'(\d+)', timeout=600)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
log('\n[local] done\n')
fout.close()
