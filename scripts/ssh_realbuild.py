#!/usr/bin/env python3
# Part 2: transfer reorganized code (build.sh, test/test_voxelizer.cpp,
# test/test_voxelizer_real.cpp), rm old test_voxelizer.cpp location, compile, run.
import pexpect, sys, re, base64, hashlib, os
JUMP_PW = '***REDACTED***'
MIG = '/tmp/migration_src'
DEST = '/work/bevfusion_migration'
FILES = [
    ('build.sh',                                    'build.sh'),
    ('lidar_voxelization/test/test_voxelizer.cpp',      'lidar_voxelization/test/test_voxelizer.cpp'),
    ('lidar_voxelization/test/test_voxelizer_real.cpp', 'lidar_voxelization/test/test_voxelizer_real.cpp'),
]
fout = open('/tmp/realbuild_dump.txt', 'w', encoding='utf-8')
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

# rm old-location test_voxelizer.cpp (moved into test/)
c.sendline(f'rm -f {DEST}/lidar_voxelization/test_voxelizer.cpp; echo RMOLD_DONE')
c.expect('RMOLD_DONE', timeout=15)
log('[local] removed old test_voxelizer.cpp location\n')

# transfer code files
for rel, target in FILES:
    data = open(os.path.join(MIG, rel), 'rb').read()
    local_md5 = hashlib.md5(data).hexdigest()
    b64 = base64.b64encode(data).decode()
    chunks = [b64[i:i+1500] for i in range(0, len(b64), 1500)]
    c.sendline('rm -f /tmp/mig.b64; echo RMK'); c.expect('RMK', timeout=10)
    for idx, ch in enumerate(chunks):
        c.sendline(f'printf %s {ch} >> /tmp/mig.b64; echo CK{idx}')
        c.expect(re.escape(f'CK{idx}') + r'\r?\n', timeout=20)
    c.sendline(f'base64 -d /tmp/mig.b64 > {DEST}/{target}; echo DECODE=$?; '
               f'echo MD5V=$(md5sum {DEST}/{target} | cut -d" " -f1); rm -f /tmp/mig.b64; echo ENDFILE')
    c.expect('DECODE=(\d+)', timeout=20); dec = c.match.group(1)
    c.expect('MD5V=([0-9a-f]{32})', timeout=20); rm = c.match.group(1)
    c.expect('ENDFILE', timeout=15)
    log(f'[local] {target}: {"OK" if (dec=="0" and rm==local_md5) else "BAD"} ({local_md5}/{rm})\n')

# compile + run
inner = r'''
set +e
cd /work/bevfusion_migration
echo "===== LS test/ ====="
ls -la lidar_voxelization/test/
echo "===== BUILD ====="
bash build.sh 2>&1 | tail -25
echo "BUILD_RC=${PIPESTATUS[0]}"
ls -l test_voxelizer test_voxelizer_real 2>&1
echo "===== RUN small test ====="
ONEAPI_DEVICE_SELECTOR=opencl:gpu ./test_voxelizer 2>&1
echo "SMALL_RC=$?"
echo "===== RUN real test (.bin 1) ====="
ONEAPI_DEVICE_SELECTOR=opencl:gpu ./test_voxelizer_real lidar_voxelization/test/291e7331922541cea98122b607d24831.bin 2>&1
echo "REAL1_RC=$?"
echo "===== RUN real test (.bin 2) ====="
ONEAPI_DEVICE_SELECTOR=opencl:gpu ./test_voxelizer_real lidar_voxelization/test/3615d82e7e8546fea5f181157f42e30b.bin 2>&1
echo "REAL2_RC=$?"
echo "===== END ALL ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZRB_EXIT=$?")
c.expect(re.escape('ZRB_EXIT=') + r'(\d+)', timeout=600)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] done, dump {os.path.getsize("/tmp/realbuild_dump.txt")}B\n')
