#!/usr/bin/env python3
# Re-transfer just build.sh (fixed set -u issue) and rebuild+run in container.
import pexpect, sys, re, base64, hashlib, os

JUMP_PW = '***REDACTED***'
MIG = '/tmp/migration_src'
DEST = '/work/bevfusion_migration'
fout = open('/tmp/rebuild_dump.txt', 'w', encoding='utf-8')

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

# --- transfer build.sh only ---
data = open(os.path.join(MIG, 'build.sh'), 'rb').read()
local_md5 = hashlib.md5(data).hexdigest()
b64 = base64.b64encode(data).decode()
chunks = [b64[i:i+1500] for i in range(0, len(b64), 1500)]
c.sendline('rm -f /tmp/mig.b64; echo RMK'); c.expect('RMK', timeout=10)
for idx, ch in enumerate(chunks):
    c.sendline(f'printf %s {ch} >> /tmp/mig.b64; echo CK{idx}')
    c.expect(re.escape(f'CK{idx}') + r'\r?\n', timeout=20)
c.sendline(f'base64 -d /tmp/mig.b64 > {DEST}/build.sh; echo DECODE=$?; '
           f'echo MD5V=$(md5sum {DEST}/build.sh | cut -d" " -f1); rm -f /tmp/mig.b64; echo ENDFILE')
c.expect('DECODE=(\d+)', timeout=20); dec = c.match.group(1)
c.expect('MD5V=([0-9a-f]{32})', timeout=20); rm = c.match.group(1)
c.expect('ENDFILE', timeout=15)
log(f'[local] build.sh: local={local_md5} remote={rm} decode={dec} '
    f'{"OK" if (dec=="0" and rm==local_md5) else "BAD"}\n')

# --- build + run ---
build_inner = r'''
set +e
cd /work/bevfusion_migration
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

c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
fout.close()
