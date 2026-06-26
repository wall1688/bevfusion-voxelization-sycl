import pexpect
f=open('/tmp/verify2.txt','w',encoding='utf-8')
c = pexpect.spawn('ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15 ***REDACTED***@***REDACTED***', timeout=60, encoding='utf-8')
i=c.expect(['password:','yes/no',pexpect.EOF,pexpect.TIMEOUT])
if i==1: c.sendline('yes'); c.expect('password:')
c.sendline('***REDACTED***'); c.expect([r'\$',r'#',pexpect.TIMEOUT],timeout=30)
c.sendline('./connect_***REDACTED***.sh'); c.expect(['***REDACTED***',pexpect.TIMEOUT],timeout=60)
c.expect([r'\$',r'#',pexpect.TIMEOUT],timeout=30)
c.sendline('echo READY9'); c.expect('READY9',timeout=20)
c.logfile_read=f
c.sendline('ls -l /work/bevfusion_migration/PERFORMANCE_REPORT.md; md5sum /work/bevfusion_migration/PERFORMANCE_REPORT.md; echo V9END')
c.expect('V9END',timeout=30)
c.logfile_read=None
c.sendline('exit'); 
try: c.expect(pexpect.EOF,timeout=10)
except: pass
f.close()
