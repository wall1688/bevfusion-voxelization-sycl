#!/usr/bin/env python3
# Transfer the 7 ported SYCL files from local /tmp/migration_src/ to the Intel
# host's /work/bevfusion_migration/ via the existing pexpect SSH tunnel
# (local -> jump ***REDACTED***@***REDACTED*** -> ./connect_***REDACTED***.sh -> ***REDACTED***@***REDACTED***).
# scp jump->intel failed (exit=1), so we stream base64 in <1500-char chunks
# through the PTY (well under the ~4096 line limit) and verify with md5sum.
import pexpect, sys, re, base64, hashlib, os

JUMP_PW = '***REDACTED***'
MIG = '/tmp/migration_src'
DEST = '/work/bevfusion_migration'

# (local_path, relative_target)
FILES = [
    ('build.sh',                                'build.sh'),
    ('common/dtype.hpp',                        'common/dtype.hpp'),
    ('common/check.hpp',                        'common/check.hpp'),
    ('common/launch.hpp',                       'common/launch.hpp'),
    ('lidar_voxelization/voxelizer.hpp',        'lidar_voxelization/voxelizer.hpp'),
    ('lidar_voxelization/voxelizer.cpp',        'lidar_voxelization/voxelizer.cpp'),
    ('lidar_voxelization/test_voxelizer.cpp',   'lidar_voxelization/test_voxelizer.cpp'),
]

fout = open('/tmp/transfer_dump.txt', 'w', encoding='utf-8')

def log(s):
    fout.write(s); fout.flush()
    sys.stdout.write(s); sys.stdout.flush()

# ---- connect to jump ----
cmd = ('ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null '
       '-o ConnectTimeout=15 ***REDACTED***@***REDACTED***')
c = pexpect.spawn(cmd, timeout=90, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1:
    c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
log('[local] on jump host\n')

# ---- go to intel host ----
c.sendline('./connect_***REDACTED***.sh')
c.expect(['***REDACTED***', pexpect.TIMEOUT], timeout=60)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('echo INTEL_READY'); c.expect('INTEL_READY', timeout=20)
log('[local] on intel host\n')

# helper: run a command on intel shell, wait for MARKER
def run(cmd, marker, timeout=60):
    c.sendline(cmd + f' ; echo {marker}_DONE=$?')
    c.expect(re.escape(marker) + r'_DONE=(\d+)', timeout=timeout)
    return c.match.group(1)

# ---- verify /work writable ----
rc = run(f'touch {DEST}/.xfer_test && rm {DEST}/.xfer_test', 'WRK', timeout=15)
log(f'[local] /work writable check exit={rc}\n')
if rc != '0':
    log('[local] FATAL: /work not writable\n')
    fout.close(); sys.exit(1)

# ---- transfer each file ----
results = []
for rel, target in FILES:
    local = os.path.join(MIG, rel)
    data = open(local, 'rb').read()
    local_md5 = hashlib.md5(data).hexdigest()
    b64 = base64.b64encode(data).decode()
    chunks = [b64[i:i+1500] for i in range(0, len(b64), 1500)]

    # ensure target dir
    tgtdir = os.path.dirname(target)
    run(f'mkdir -p {DEST}/{tgtdir}', 'MK', timeout=15)
    run('rm -f /tmp/mig.b64', 'RM', timeout=10)

    for idx, ch in enumerate(chunks):
        # base64 alphabet has no shell-special chars; safe unquoted as one arg
        c.sendline(f'printf %s {ch} >> /tmp/mig.b64; echo CK{idx}')
        c.expect(re.escape(f'CK{idx}') + r'\r?\n', timeout=30)

    # decode to target, capture remote md5 with a clear prefix
    c.sendline(
        f'base64 -d /tmp/mig.b64 > {DEST}/{target} 2>/tmp/dec.err; '
        f'echo DECODE=$?; rm -f /tmp/mig.b64; '
        f'echo MD5V=$(md5sum {DEST}/{target} | cut -d" " -f1); echo ENDFILE'
    )
    c.expect('DECODE=(\d+)', timeout=30)
    dec_rc = c.match.group(1)
    c.expect('MD5V=([0-9a-f]{32})', timeout=20)
    remote_md5 = c.match.group(1)
    c.expect('ENDFILE', timeout=15)

    ok = (dec_rc == '0' and remote_md5 == local_md5)
    results.append((target, ok, local_md5, remote_md5))
    log(f'[local] {target}: local={local_md5} remote={remote_md5} '
        f'decode={dec_rc} {"OK" if ok else "MISMATCH"}\n')

# ---- summary ----
allok = all(r[1] for r in results)
log('\n[local] === TRANSFER SUMMARY ===\n')
for t, ok, lm, rm in results:
    log(f'  {"OK " if ok else "BAD"} {t}\n')
log(f'[local] all files transferred correctly: {allok}\n')

# ---- list dest tree ----
c.sendline(f'find {DEST} -type f -printf "%p %s\\n" | sort; echo LISTER_DONE')
c.expect('LISTER_DONE', timeout=30)

# ---- if all OK, build + run inside container (writable mount, no :ro) ----
if allok:
    build_inner = r'''
set +e
cd /work/bevfusion_migration
echo "=====LS====="
ls -la
ls -la common lidar_voxelization
echo "=====BUILD====="
bash build.sh
echo "BUILD_EXIT=$?"
echo "=====RUN====="
./test_voxelizer
echo "RUN_EXIT=$?"
echo "=====ALL_DONE====="
'''
    b64 = base64.b64encode(build_inner.encode()).decode()
    docker_cmd = (
        'docker run --rm --device /dev/dri --group-add 992 --cap-add=SYS_ADMIN '
        '-e ONEAPI_DEVICE_SELECTOR=opencl:gpu -v /work/:/work/ '
        '--entrypoint /bin/bash intel/tfcc:bevfusion '
        f"-c 'echo {b64} | base64 -d | bash'"
    )
    c.logfile_read = fout
    c.sendline(docker_cmd + ' ; echo ZBR_7733_EXIT=$?')
    c.expect(re.escape('ZBR_7733_EXIT=') + r'(\d+)', timeout=600)
    c.logfile_read = None

# ---- exit cleanly ----
c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
fout.close()
log(f'\n[local] dump size: {os.path.getsize("/tmp/transfer_dump.txt")}\n')
