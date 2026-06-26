import pexpect, sys, re
cmd = 'ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15 ***REDACTED***@***REDACTED***'
c = pexpect.spawn(cmd, timeout=60, encoding='utf-8')
c.logfile_read = sys.stdout
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1: c.sendline('yes'); c.expect('password:')
c.sendline('***REDACTED***')
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
def run(cmd, marker='ZZC_2207'):
    c.sendline(cmd + f' ; echo {marker}_EXIT=$?')
    c.expect(re.escape(marker)+r'_EXIT=(\d+)', timeout=60)
run('echo "=====connect_***REDACTED***.sh====="; cat ~/connect_***REDACTED***.sh 2>/dev/null || cat ./connect_***REDACTED***.sh 2>/dev/null || find ~ -maxdepth 2 -name connect_***REDACTED***.sh 2>/dev/null')
c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
