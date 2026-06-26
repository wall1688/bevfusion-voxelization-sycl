import pexpect, sys, re, base64

cmd = 'ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15 ***REDACTED***@***REDACTED***'
c = pexpect.spawn(cmd, timeout=90, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1:
    c.sendline('yes'); c.expect('password:')
c.sendline('***REDACTED***')
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('./connect_***REDACTED***.sh')
c.expect(['***REDACTED***', pexpect.TIMEOUT], timeout=60)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('echo INTEL_OK'); c.expect('INTEL_OK', timeout=20)

inner = r'''
set +e
source /opt/intel/oneapi/setvars.sh > /tmp/sv.log 2>&1
echo "SETVARS exit=$?"
source /opt/intel/openvino/setupvars.sh > /tmp/ov.log 2>&1
echo "OPENVINO setupvars exit=$?"
echo "===== sycl-ls ====="
sycl-ls 2>&1 | head -20
echo "===== (a) user: test ====="
/work/bevfusion_migration/test 2>&1
echo "exit=$?"
echo "===== (a) user: vector-add-usm ====="
/work/bevfusion_migration/vector-add-usm 2>&1
echo "exit=$?"
echo "===== (b) container test_pointpillars_voxelizer --synthetic ====="
cd /home/tfcc/bevfusion/build
ls -l test_pointpillars_voxelizer 2>&1
./test_pointpillars_voxelizer --synthetic 2>&1
echo "exit=$?"
echo "===== END ALL ====="
'''
b64 = base64.b64encode(inner.encode()).decode()

docker_cmd = (
    'docker run --rm --device /dev/dri --group-add 992 --cap-add=SYS_ADMIN '
    '-e ONEAPI_DEVICE_SELECTOR=opencl:gpu -v /work/:/work/:ro '
    '--entrypoint /bin/bash intel/tfcc:bevfusion '
    f"-c 'echo {b64} | base64 -d | bash'"
)
fout = open('/tmp/run_dump.txt','w',encoding='utf-8')
c.logfile_read = fout
c.sendline(docker_cmd + ' ; echo ZZR_8821_EXIT=$?')
c.expect(re.escape('ZZR_8821_EXIT=') + r'(\d+)', timeout=400)
fout.close()
c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
import os; print("DUMP_SIZE", os.path.getsize('/tmp/run_dump.txt'))
