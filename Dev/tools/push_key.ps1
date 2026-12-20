$ErrorActionPreference = 'Stop'
Import-Module Posh-SSH
$ip = '192.168.0.116'
$pub = (Get-Content "$env:USERPROFILE\.ssh\h700_key.pub" -Raw).Trim()
$pass = ConvertTo-SecureString 'root' -AsPlainText -Force
$cred = New-Object System.Management.Automation.PSCredential('root', $pass)
$s = New-SSHSession -ComputerName $ip -Credential $cred -AcceptKey -Force
$cmd = "mkdir -p ~/.ssh && chmod 700 ~/.ssh && grep -qF '$pub' ~/.ssh/authorized_keys 2>/dev/null || echo '$pub' >> ~/.ssh/authorized_keys; chmod 600 ~/.ssh/authorized_keys; echo PUSHED; whoami; uname -a"
$r = Invoke-SSHCommand -SessionId $s.SessionId -Command $cmd
$r.Output
Remove-SSHSession -SessionId $s.SessionId | Out-Null
