#!/usr/bin/env python3
# Re-transfer the 3 fixed files, compile on HOST, run on host (opencl backend),
# fall back to container run if host run fails.
import pexpect, sys, re, base64, hashlib, os
JUMP_PW = '***REDACTED***'
MIG = '/tmp/migration_src'
DEST = '/work/bevfusion_migration'
FILES = [
    ('lidar_voxelization/voxelizer.hpp',      'lidar_voxelization/voxelizer.hpp'),
    ('lidar_voxelization/voxelizer.cpp',      'lidar_voxelization/voxelizer.cpp'),
    ('lidar_voxelization/test_voxelizer.cpp', 'lidar_voxelization/test_voxelizer.cpp'),
]
fout = open('/tmp/fixbuild_dump.txt', 'w', encoding='utf-8')
def log(s):
    fout.write(s); fout.flush(); sys.stdout.write(s); sys.stdout.flush()

cmd = ('ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null '
       '-o ConnectTimeout=15 ***REDACTED***@***REDACTED***')
c = pexpect.spawn(cmd, timeout=90, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1:
    c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('./connect_***REDACTED***.sh')
c.expect(['***REDACTED***', pexpect.TIMEOUT], timeout=60)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('echo INTEL_READY'); c.expect('INTEL_READY', timeout=20)
log('[local] on intel host\n')

# --- transfer 3 files ---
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

# --- compile + run script (runs ON THE HOST) ---
inner = r'''
set +e
echo "===== HOST COMPILE ====="
cd /work/bevfusion_migration
bash build.sh 2>&1 | tail -30
echo "BUILD_RC=${PIPESTATUS[0]}"
ls -l test_voxelizer 2>&1
if [ ! -x test_voxelizer ]; then echo "NO_BINARY"; echo "===== END ====="; exit 0; fi

echo "===== HOST RUN (opencl backend) ====="
ONEAPI_DEVICE_SELECTOR=opencl:gpu ./test_voxelizer 2>&1
echo "HOST_RUN_RC=$?"

echo "===== END HOSTBUILD ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZHB_EXIT=$?")
c.expect(re.escape('ZHB_EXIT=') + r'(\d+)', timeout=500)
c.logfile_read = None

# --- if host run failed (segfault/nonzero), try container run ---
# Check the dump for HOST_RUN_RC
fout.flush()
dump = open('/tmp/fixbuild_dump.txt').read()
need_container = ('HOST_RUN_RC=0' not in dump) or ('ALL TESTS PASSED' not in dump)
if need_container and 'NO_BINARY' not in dump:
    log('\n[local] host run did not pass -> trying CONTAINER run (opencl backend)\n')
    cinner = r'''
set +e
source /opt/intel/oneapi/setvars.sh > /tmp/sv.log 2>&1
cd /work/bevfusion_migration
echo "===== CONTAINER RUN (opencl backend) ====="
ONEAPI_DEVICE_SELECTOR=opencl:gpu ./test_voxelizer 2>&1
echo "CONTAINER_RUN_RC=$?"
echo "===== END CONTAINER ====="
'''
    cb64 = base64.b64encode(cinner.encode()).decode()
    docker_cmd = (
        'docker run --rm --device /dev/dri --group-add 992 --cap-add=SYS_ADMIN '
        '-e ONEAPI_DEVICE_SELECTOR=opencl:gpu -v /work/:/work/ '
        '--entrypoint /bin/bash intel/tfcc:bevfusion '
        f"-c 'echo {cb64} | base64 -d | bash'"
    )
    c.logfile_read = fout
    c.sendline(docker_cmd + ' ; echo ZCR_EXIT=$?')
    c.expect(re.escape('ZCR_EXIT=') + r'(\d+)', timeout=500)
    c.logfile_read = None

c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
fout.close()
log(f'\n[local] done, dump size {os.path.getsize("/tmp/fixbuild_dump.txt")}\n')
