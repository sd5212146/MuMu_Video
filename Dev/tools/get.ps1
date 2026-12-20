param([Parameter(Mandatory=$true)][string]$Remote, [Parameter(Mandatory=$true)][string]$Local, [string]$Ip='192.168.0.116')
$ErrorActionPreference = 'Stop'
Import-Module Posh-SSH
$pass = ConvertTo-SecureString 'root' -AsPlainText -Force
$cred = New-Object System.Management.Automation.PSCredential('root', $pass)
New-Item -ItemType Directory -Force -Path $Local | Out-Null
Get-SCPItem -ComputerName $Ip -Credential $cred -AcceptKey -Path $Remote -Destination $Local -PathType File -Force
Write-Host "DL done -> $Local"
