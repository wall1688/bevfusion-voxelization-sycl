import pexpect, sys, re, base64

def connect():
    cmd = 'ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15 ***REDACTED***@***REDACTED***'
    c = pexpect.spawn(cmd, timeout=60, encoding='utf-8')
    i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
    if i == 1:
        c.sendline('yes'); c.expect('password:')
    c.sendline('***REDACTED***')
    c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
    return c

def run(c, cmd, timeout=600, marker='ZZFETCH_7741'):
    c.sendline(cmd + f' ; echo {marker}_EXIT=$?')
    c.expect(re.escape(marker) + r'_EXIT=(\d+)', timeout=timeout)
    return c.match.group(1)

c = connect()
c.sendline('echo CONN_OK'); c.expect('CONN_OK', timeout=15)
c.sendline('./connect_***REDACTED***.sh')
c.expect(['***REDACTED***', pexpect.TIMEOUT], timeout=60)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('echo INTEL_OK'); c.expect('INTEL_OK', timeout=20)

inner = r'''
echo "=====TREE src====="
find /home/tfcc/bevfusion/src -type f | sort
echo "=====GREP cvops====="
grep -rilE 'resize|remap|cvtcolor|nonmax|nms|normalize|rotate' /home/tfcc/bevfusion/src 2>/dev/null
echo "=====FILE: README.md====="
cat /home/tfcc/bevfusion/README.md 2>/dev/null
echo "=====FILE: CMakeLists.txt====="
cat /home/tfcc/bevfusion/CMakeLists.txt 2>/dev/null
echo "=====FILE: build.sh====="
cat /home/tfcc/bevfusion/build.sh 2>/dev/null
echo "=====FILE: voxelizer_sycl.hpp====="
cat /home/tfcc/bevfusion/src/bevfusion_unified/voxelizer_sycl.hpp 2>/dev/null
echo "=====FILE: voxelizer_sycl.cpp====="
cat /home/tfcc/bevfusion/src/bevfusion_unified/voxelizer_sycl.cpp 2>/dev/null
echo "=====FILE: pp_voxelizer.hpp====="
cat /home/tfcc/bevfusion/src/pointpillars/voxelizer.hpp 2>/dev/null
echo "=====FILE: pp_voxelizer.cpp====="
cat /home/tfcc/bevfusion/src/pointpillars/voxelizer.cpp 2>/dev/null
echo "=====FILE: voxelizer_utils.hpp====="
cat /home/tfcc/bevfusion/src/common/voxelizer_utils.hpp 2>/dev/null
echo "=====FILE: test_pointpillars_voxelizer.cpp====="
cat /home/tfcc/bevfusion/test/test_pointpillars_voxelizer.cpp 2>/dev/null
echo "=====END ALL====="
'''
b64 = base64.b64encode(inner.encode()).decode()

# log to file only
fout = open('/tmp/container_dump.txt', 'w', encoding='utf-8')
c.logfile_read = fout

run(c, f'docker run --rm --device /dev/dri --group-add 992 --cap-add=SYS_ADMIN -e ONEAPI_DEVICE_SELECTOR=opencl:gpu --entrypoint /bin/bash intel/tfcc:bevfusion -c \'echo {b64} | base64 -d | bash\'',
    timeout=600)

fout.close()
c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)

# report sizes
import os
sz = os.path.getsize('/tmp/container_dump.txt')
print(f"DUMP_SIZE={sz} bytes")
