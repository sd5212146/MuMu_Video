param([Parameter(Mandatory=$true)][string]$Local, [Parameter(Mandatory=$true)][string]$Remote, [string]$Ip='192.168.0.119')
$ErrorActionPreference = 'Stop'
Import-Module Posh-SSH
$pass = ConvertTo-SecureString 'root' -AsPlainText -Force
$cred = New-Object System.Management.Automation.PSCredential('root', $pass)
Set-SCPItem -ComputerName $Ip -Credential $cred -AcceptKey -Path $Local -Destination $Remote -Force
Write-Host "UP done -> $Remote"
