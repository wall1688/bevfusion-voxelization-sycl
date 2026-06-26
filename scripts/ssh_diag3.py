#!/usr/bin/env python3
# Reveal the REAL compile command used by the bevfusion build, and find any c++ compiler.
import pexpect, sys, re, base64, os
JUMP_PW = '***REDACTED***'
fout = open('/tmp/diag3_dump.txt', 'w', encoding='utf-8')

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

inner = r'''
set +e
echo "===== bevfusion build.sh ====="
cat /home/tfcc/bevfusion/build.sh
echo "===== /usr/bin/c++ identity ====="
readlink -f /usr/bin/c++
/usr/bin/c++ --version 2>&1 | head -3
echo "===== the weird compiler subdir ====="
ls -la /opt/intel/oneapi/compiler/2025.3/bin/compiler/ 2>&1
echo "===== any clang* / dpcpp / icpx anywhere (full) ====="
find / \( -name 'clang*' -o -name 'dpcpp' -o -name 'icpx' -o -name 'icx' \) -type f 2>/dev/null | head -30
echo "===== compile_commands.json: first 2 entries (the real compile invocation) ====="
python3 -c "import json;d=json.load(open('/home/tfcc/bevfusion/build/compile_commands.json'));[print('CMD['+str(i)+']:',e['command'][:400],'\n  FILE:',e['file'],'\n') for i,e in enumerate(d[:3])]" 2>&1
echo "===== is bevfusion src actually SYCL? ====="
grep -rl 'sycl' /home/tfcc/bevfusion/src 2>/dev/null | head
echo "--- a voxelizer src head ---"
find /home/tfcc/bevfusion/src -name '*voxel*' 2>/dev/null
echo "===== g++ -fsycl support? ====="
echo 'int main(){return 0;}' > /tmp/t.cpp
g++ -fsycl /tmp/t.cpp -o /tmp/t 2>&1 | head -5
echo "g++ -fsycl exit=$?"
echo "===== END DIAG3 ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
docker_cmd = (
    'docker run --rm --device /dev/dri --group-add 992 --cap-add=SYS_ADMIN '
    '-e ONEAPI_DEVICE_SELECTOR=opencl:gpu -v /work/:/work/ '
    '--entrypoint /bin/bash intel/tfcc:bevfusion '
    f"-c 'echo {b64} | base64 -d | bash'"
)
c.logfile_read = fout
c.sendline(docker_cmd + ' ; echo ZDIAG3_7720_EXIT=$?')
c.expect(re.escape('ZDIAG3_7720_EXIT=') + r'(\d+)', timeout=300)
c.logfile_read = None
c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
fout.close()
print("done", os.path.getsize('/tmp/diag3_dump.txt'))
