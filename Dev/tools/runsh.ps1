param(
  [Parameter(Mandatory=$true)][string]$Script,   # 本地 .sh 路径
  [string]$Args2 = "",
  [int]$Timeout = 120
)
# 上传并在设备上执行一个 shell 脚本(避免 PowerShell 嵌套引号把命令拆坏)
$ErrorActionPreference = 'Stop'
$tools = $PSScriptRoot
$name = [IO.Path]::GetFileNameWithoutExtension($Script) + ".sh"
$remote = "/tmp/$name"
& powershell -ExecutionPolicy Bypass -File "$tools\put.ps1" $Script "/tmp"
& powershell -ExecutionPolicy Bypass -File "$tools\rc.ps1" "sed -i 's/\r$//' $remote; bash $remote $Args2" $Timeout
