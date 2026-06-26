import pexpect, sys, re, base64

cmd = 'ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15 ***REDACTED***@***REDACTED***'
c = pexpect.spawn(cmd, timeout=60, encoding='utf-8')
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
cd /work/bevfusion_migration || exit 1
for f in test.cpp test_buffer.cpp vector-add-host.cpp vector-add-usm.cpp; do
  echo "=====FILE: $f====="
  cat "$f"
  echo "=====END $f====="
done
echo "=====COMPILED BINARIES====="
file test test_buffer test_buffer_debug vector-add-usm 2>/dev/null
echo "=====END ALL====="
'''
b64 = base64.b64encode(inner.encode()).decode()

fout = open('/tmp/work_dump.txt','w',encoding='utf-8')
c.logfile_read = fout
c.sendline(f'bash -c \'echo {b64} | base64 -d | bash\'' + ' ; echo ZZW2_3310_EXIT=$?')
c.expect(re.escape('ZZW2_3310_EXIT=') + r'(\d+)', timeout=120)
fout.close()
c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
import os; print("DUMP_SIZE", os.path.getsize('/tmp/work_dump.txt'))
