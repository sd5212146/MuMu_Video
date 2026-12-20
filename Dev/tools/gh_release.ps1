# Upload a GitHub Release with assets, fully from the command line.
# Reused across projects: edit only the block below.
# Requires: Git for Windows (credential stored in Windows Credential Manager),
#           and the local HTTP proxy running if the network needs it.

$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

# ===================== EDIT THESE =====================
$root      = 'e:\Program\MuMuVideo-Open'          # local repo root
$owner     = 'sd5212146'                          # GitHub account
$repo      = 'MuMu_Video'                         # repository name
$tag       = 'v0.3.1'                             # release tag
$title     = 'MuMuVideo v0.3.1 (H700 / MIYOO / Android)'
$bodyFile  = 'Dev\_scratch\release_body.md'       # release notes, UTF-8, relative to $root
$assetGlob = 'Dev\release\*.zip'                  # attachments to upload, relative to $root
$proxy     = 'http://127.0.0.1:10808'             # set to '' if no proxy is needed
# ======================================================

$api = "https://api.github.com/repos/$owner/$repo"

# ---- take token from Git Credential Manager, never print it ----
$lines = ("protocol=https`nhost=github.com`n`n" | git credential fill)
$token = ($lines | ForEach-Object { if ($_ -like 'password=*') { $_.Substring(9) } } | Select-Object -First 1)
if ([string]::IsNullOrWhiteSpace($token)) { throw 'git credential fill returned no token' }
Write-Output ("token acquired, length=" + $token.Length)
$H = @{ Authorization = ('Bearer ' + $token); 'User-Agent' = 'mumu-release' }
if ($proxy) { $P = @{ Proxy = $proxy } } else { $P = @{} }

# ---- release body ----
# NB: do NOT use Get-Content here. Its output string carries PSPath/PSDrive note
# properties, ConvertTo-Json turns it into an object and GitHub answers 422.
$bodyText = [IO.File]::ReadAllText((Join-Path $root $bodyFile), [Text.Encoding]::UTF8)
Write-Output ("body chars=" + $bodyText.Length)
$json = @{
    tag_name         = $tag
    target_commitish = 'main'
    name             = $title
    body             = $bodyText
    draft            = $false
    prerelease       = $false
} | ConvertTo-Json -Depth 5
$bytes = [Text.Encoding]::UTF8.GetBytes($json)

# ---- reuse existing release for this tag, otherwise create ----
$rel = $null
try {
    $rel = Invoke-RestMethod -Method Get -Uri "$api/releases/tags/$tag" -Headers $H -TimeoutSec 60 @P
    Write-Output ("reuse existing release id=" + $rel.id)
} catch {
    Write-Output 'no existing release for this tag, creating one'
}
if (-not $rel) {
    try {
        $rel = Invoke-RestMethod -Method Post -Uri "$api/releases" -Headers $H `
            -ContentType 'application/json; charset=utf-8' -Body $bytes -TimeoutSec 120 @P
        Write-Output ("created release id=" + $rel.id)
    } catch {
        $msg = $_.ErrorDetails.Message; if (-not $msg) { $msg = $_.Exception.Message }
        if ($msg.Length -gt 400) { $msg = $msg.Substring(0, 400) }
        throw "create release failed: $msg"
    }
}
Write-Output ("html_url = " + $rel.html_url)

# ---- upload assets ----
Set-Location $root
foreach ($f in Get-ChildItem $assetGlob) {
    $up = ($rel.upload_url -replace '\{\?name,label\}', '') + '?name=' + [Uri]::EscapeDataString($f.Name)
    Write-Output ("uploading " + $f.Name + " (" + [Math]::Round($f.Length / 1MB, 2) + " MB) ...")
    try {
        $r = Invoke-RestMethod -Method Post -Uri $up -Headers $H `
            -ContentType 'application/zip' -InFile $f.FullName -TimeoutSec 1800 @P
        Write-Output ("  ok: " + $r.name + " | " + [Math]::Round($r.size / 1MB, 2) + " MB | state=" + $r.state)
    } catch {
        $msg = $_.ErrorDetails.Message; if (-not $msg) { $msg = $_.Exception.Message }
        if ($msg.Length -gt 300) { $msg = $msg.Substring(0, 300) }
        Write-Output ("  FAIL: " + $f.Name + " -> " + $msg)
    }
}
Write-Output 'DONE'
