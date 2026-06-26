#!/usr/bin/env python3
# C-path opt1: transfer launch.hpp + build.sh, build, A/B seq_cst vs relaxed atomics.
import pexpect, sys, re, base64, hashlib, os
JUMP_PW = '***REDACTED***'
MIG = '/tmp/migration_src'; DEST = '/work/bevfusion_migration'
FILES = ['common/launch.hpp', 'build.sh']
fout = open('/tmp/profile_dump3.txt', 'w', encoding='utf-8')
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

def transfer(rel):
    data = open(os.path.join(MIG, rel), 'rb').read()
    local_md5 = hashlib.md5(data).hexdigest()
    b64 = base64.b64encode(data).decode()
    chunks = [b64[i:i+1500] for i in range(0, len(b64), 1500)]
    c.sendline('rm -f /tmp/mig.b64; echo RMK'); c.expect('RMK', timeout=10)
    for idx, ch in enumerate(chunks):
        c.sendline(f'printf %s {ch} >> /tmp/mig.b64; echo CK{idx}')
        c.expect(re.escape(f'CK{idx}') + r'\r?\n', timeout=20)
    c.sendline(f'base64 -d /tmp/mig.b64 > {DEST}/{rel}; echo DECODE=$?; echo MD5V=$(md5sum {DEST}/{rel} | cut -d" " -f1); rm -f /tmp/mig.b64; echo ENDFILE')
    c.expect('DECODE=(\d+)', timeout=20); c.expect('MD5V=([0-9a-f]{32})', timeout=20); c.expect('ENDFILE', timeout=15)
    log(f'[local] {rel} local_md5={local_md5}\n')
for rel in FILES: transfer(rel)

inner = r'''
set +e
cd /work/bevfusion_migration
echo "===== BUILD ====="
bash build.sh 2>&1 | tail -16
echo "BUILD_RC=${PIPESTATUS[0]}"
ls -l test_voxelizer_profile test_voxelizer_profile_relaxed test_voxelizer_real_relaxed 2>&1

echo "===== CORRECTNESS seq_cst (baseline) ====="
for b in 291e7331922541cea98122b607d24831 3615d82e7e8546fea5f181157f42e30b; do
  echo "--- real $b ---"
  ONEAPI_DEVICE_SELECTOR=opencl:gpu ./test_voxelizer_real lidar_voxelization/test/$b.bin 2>&1 | tail -6
done
echo "===== CORRECTNESS relaxed (opt1) ====="
for b in 291e7331922541cea98122b607d24831 3615d82e7e8546fea5f181157f42e30b; do
  echo "--- real_relaxed $b ---"
  ONEAPI_DEVICE_SELECTOR=opencl:gpu ./test_voxelizer_real_relaxed lidar_voxelization/test/$b.bin 2>&1 | tail -6
done

echo "===== PROFILE seq_cst (baseline) ====="
for b in 291e7331922541cea98122b607d24831 3615d82e7e8546fea5f181157f42e30b synth_50000 synth_100000; do
  echo "--- profile $b ---"
  ONEAPI_DEVICE_SELECTOR=opencl:gpu VOX_PROFILE=1 ./test_voxelizer_profile lidar_voxelization/test/$b.bin 20 XYZ 2>&1 | grep -E 'loaded|voxels produced|build_hash|voxelization|reduce_mean|kernel sum|wall|overhead|throughput'
done
echo "===== PROFILE relaxed (opt1) ====="
for b in 291e7331922541cea98122b607d24831 3615d82e7e8546fea5f181157f42e30b synth_50000 synth_100000; do
  echo "--- profile_relaxed $b ---"
  ONEAPI_DEVICE_SELECTOR=opencl:gpu VOX_PROFILE=1 ./test_voxelizer_profile_relaxed lidar_voxelization/test/$b.bin 20 XYZ 2>&1 | grep -E 'loaded|voxels produced|build_hash|voxelization|reduce_mean|kernel sum|wall|overhead|throughput'
done
echo "===== END ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZPROF3_EXIT=$?")
c.expect(re.escape('ZPROF3_EXIT=') + r'(\d+)', timeout=900)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
log('\n[local] done\n')
fout.close()
