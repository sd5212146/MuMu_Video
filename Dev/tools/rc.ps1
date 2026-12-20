param([Parameter(Mandatory=$true)][string]$Cmd, [int]$Timeout=120, [string]$Ip='192.168.0.116')
$ErrorActionPreference = 'Stop'
Import-Module Posh-SSH
$pass = ConvertTo-SecureString 'root' -AsPlainText -Force
$cred = New-Object System.Management.Automation.PSCredential('root', $pass)
$s = New-SSHSession -ComputerName $Ip -Credential $cred -AcceptKey -Force
try {
  $r = Invoke-SSHCommand -SessionId $s.SessionId -Command $Cmd -TimeOut $Timeout
  $r.Output
  if ($r.Error) { Write-Host "---STDERR---"; Write-Host $r.Error }
} finally {
  Remove-SSHSession -SessionId $s.SessionId | Out-Null
}
