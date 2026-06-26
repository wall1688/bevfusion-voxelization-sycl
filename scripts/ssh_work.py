import pexpect, sys, re, base64

cmd = 'ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15 ***REDACTED***@***REDACTED***'
c = pexpect.spawn(cmd, timeout=60, encoding='utf-8')
c.logfile_read = sys.stdout
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1:
    c.sendline('yes'); c.expect('password:')
c.sendline('***REDACTED***')
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('./connect_***REDACTED***.sh')
c.expect(['***REDACTED***', pexpect.TIMEOUT], timeout=60)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('echo INTEL_OK'); c.expect('INTEL_OK', timeout=20)
print("\n[INTEL OK]\n")

inner = r'''
echo "=====LS /work====="
ls -la /work 2>/dev/null
echo "=====TREE bevfusion_migration====="
find /work/bevfusion_migration -maxdepth 3 -type f 2>/dev/null | sort
echo "=====DIRS====="
find /work/bevfusion_migration -maxdepth 3 -type d 2>/dev/null | sort
echo "=====FILE LIST WITH SIZE====="
ls -laR /work/bevfusion_migration 2>/dev/null | head -100
echo "=====END META====="
'''
b64 = base64.b64encode(inner.encode()).decode()

def run(cmd, timeout=120, marker='ZZW_3310'):
    c.sendline(cmd + f' ; echo {marker}_EXIT=$?')
    c.expect(re.escape(marker) + r'_EXIT=(\d+)', timeout=timeout)

run(f'bash -c \'echo {b64} | base64 -d | bash\'', timeout=120)

c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
