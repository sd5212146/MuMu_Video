# 把项目推上 GitHub 的标准流程

> 适用环境：Windows + PowerShell（不支持 `&&`，用 `;`）+ Git for Windows + HTTPS 远端。
> 本流程在 `MuMu_Video` 上完整跑通（2026-12-20，128 文件 / 1.75 MB，工作区原本 747 MB）。
> 一句话：**体检 → .gitignore → .gitattributes → README/LICENSE → init+commit → 网页建空仓库 → push → 验证**。

---

## 1. 开工前体检（最容易跳过、后果最麻烦）

先搞清楚「要传什么」和「有没有传错东西」，别看一眼目录就 `git add -A`。

```powershell
cd <项目根>
# 总大小 + 大于 1MB 的元凶
[math]::Round((Get-ChildItem -Recurse -File -Force -EA SilentlyContinue | Measure-Object Length -Sum).Sum/1MB,1)
Get-ChildItem -Recurse -File -Force -EA SilentlyContinue | Where-Object {$_.Length -gt 1MB} |
  Sort-Object Length -Desc | Select-Object -First 20 @{n='MB';e={[math]::Round($_.Length/1MB,1)}},FullName
# 各顶层目录占比，决定 ignore 谁
Get-ChildItem -Directory | ForEach-Object {
  $s=(Get-ChildItem $_.FullName -Recurse -File -Force -EA SilentlyContinue | Measure-Object Length -Sum).Sum
  [pscustomobject]@{MB=[math]::Round($s/1MB,1);Dir=$_.Name} } | Sort-Object MB -Desc
```

**必须扫的两类敏感内容**（公开仓库里删不掉，历史永久留存）：

```powershell
# 真密钥 / token / 私钥
Select-String -Path (git ls-files) -Pattern 'ghp_|github_pat_|-----BEGIN .*PRIVATE KEY-----' -EA SilentlyContinue
# 内网 IP、设备口令、邮箱（掌机项目尤其常见：root@192.168.x.x + 密码）
Select-String -Path (git ls-files) -Pattern '192\.168\.|10\.0\.|sshpass|密码|root@' -EA SilentlyContinue
```

判定原则：
- 构建产物（`build/`、`.gradle/`、`*.apk`、`__pycache__/`、`local.properties`）→ **一律不入库**
- 随包第三方依赖（几十 MB 的 tar.gz / aar）→ 不入库，README 写清怎么获取
- 厂商 SDK 文档（PDF / docx）→ 不入库，那是别人的版权
- 内网 IP + 设备默认口令 → 实验室设备可接受，但要**明确告知用户并留一句「想撤就改写历史」**
- 真实邮箱 → 别让它进提交历史，用 noreply 邮箱（见 §5）

---

## 2. `.gitignore`

放项目根。MuMu 系列可直接抄的骨架：

```gitignore
# 构建产物
**/build/
.gradle/
.kotlin/
local.properties
*.apk

# Python
__pycache__/
*.py[cod]

# 开发临时区（探测脚本 / 备份 / 日志 / 出包 / 随包依赖）
_scratch/
log/
release/
deps/

# 厂商资料（第三方文档不公开分发）
*.pdf
*.docx

# 系统 / 编辑器
Thumbs.db
desktop.ini
.DS_Store
*.bak
```

⚠️ 写 `*.pdf` 这种全局规则前先确认没有**项目自己的**图片/文档被误伤（比如 README 引用的截图）。需要保留时改成带路径的 `Dev/tools/*.pdf`。

---

## 3. `.gitattributes`（本流程唯一的技术硬坑）

Windows 版 Git 默认 `core.autocrlf=true`，会把文本文件在工作区转成 CRLF。**对要拿到 Linux 设备上跑的 `.sh` 脚本是致命的** —— 克隆下来执行直接报 `$'\r': command not found`。

```gitattributes
# 设备上跑的脚本必须是 LF
*.sh   text eol=lf

*.py   text
*.md   text
*.txt  text
*.json text
*.kts  text
*.xml  text
*.c    text
*.bat  text eol=crlf
*.ps1  text eol=crlf

# 二进制禁止换行转换
*.png  binary
*.jpg  binary
*.so   binary
*.zip  binary
*.tar  binary
*.gz   binary
*.apk  binary
```

`.gitattributes` 优先级高于任何本地 `core.autocrlf`，**写进仓库就对所有克隆者生效**，这才是根治。

改完属性要重新入索引才生效（首次提交时无所谓，补改时执行）：

```powershell
git rm -r --cached . -q; git add -A
```

验证（提交后跑，应为 0）：

```powershell
$bad=0; foreach($f in (git ls-files '*.sh')) {
  if ((git cat-file -p "HEAD:$f") -join "`n" | Select-String "`r" -Quiet) { $bad++; echo "含CR: $f" } }; $bad
```

---

## 4. README 与 LICENSE

**README**：内容必须逐条核对源码/现有文档，不许编。可用信息源：`build.gradle.kts`（依赖与 SDK 版本）、`core/config.py`（版本号）、发布包里的 `readme-*.txt`（用户视角功能表）。至少包含：项目一句话定位、支持平台对照表、功能清单、目录结构、构建运行方式、许可声明。

**LICENSE 怎么选**：

| 情况 | 选择 |
| --- | --- |
| 链接了 GPL 库（libmpv / mpv / libVLC / VLC） | **GPL-2.0+**，否则自己的代码标 MIT 存在许可冲突 |
| 纯自研 / 只依赖宽松库（SDL zlib、Pillow MIT） | MIT 或 Apache-2.0 |
| 只想先放上去、以后再定 | 不加 LICENSE（= 保留所有权利，别人只能阅读不可复用） |

**取 GPL-2.0 全文的免联网办法**（`gnu.org` 在国内经常 TLS 握手超时）：

```powershell
# Git for Windows 自带的就是 GPL-2.0 正文，但开头 21 行是 Git 自己的声明，要跳掉
Get-Content 'C:\Program Files\Git\LICENSE.txt' | Select-Object -Skip 21 | Set-Content -Encoding UTF8 LICENSE
Get-Content LICENSE -TotalCount 3    # 校验：应以 "GNU GENERAL PUBLIC LICENSE" 开头
```

---

## 5. 本地初始化与提交

```powershell
cd <项目根>
git init -b main          # 必须 -b main，GitHub 默认分支是 main
git add -A
```

**提交身份：用仓库级 noreply 邮箱**，别把 QQ/ gmail 邮箱公开贴进历史（会被爬虫抓走发垃圾邮件）。

```powershell
# 1) 查自己的数字 ID（公开接口，无需登录）
Invoke-RestMethod https://api.github.com/users/<用户名> | Select-Object id, login, name
# 2) 只写本仓库，不动全局配置
git config --local user.name  "<显示名>"
git config --local user.email "<数字ID>+<用户名>@users.noreply.github.com"
```

**提交前三项强制自查**（这三条能挡住 90% 的事故）：

```powershell
(git diff --cached --name-only).Count                                  # 文件数是否合理
git diff --cached --name-only | Select-String 'build/|\.gradle|local.properties|\.apk$'   # 应为空
git diff --cached --name-only | ForEach-Object { $i=Get-Item -LiteralPath ([regex]::Unescape($_.Replace('"',''))) -EA SilentlyContinue; if($i -and $i.Length -gt 1MB){$i.Name} }  # 应为空
```

然后提交（多个 `-m` 生成多段说明，比一次写长字符串干净）：

```powershell
git commit -m "Initial commit: <项目名> v<版本>" -m "<要点>" -m "构建产物与发布包不入库, 见 .gitignore。"
```

---

## 6. 网页建空仓库（必须手动，创建仓库需要登录态）

打开 **https://github.com/new**：

1. Repository name 填名字（想跟已有仓库对齐就沿用命名风格）
2. Visibility 选 Public / Private
3. **下面三项全部不要勾**：`Add a README file`、`Add .gitignore`、`Choose a license`
   —— 勾任何一个，远端就会多出一个本地没有的提交，首次 push 必然 `rejected (fetch first)`，得回头删。
4. **Hash algorithm 保持 SHA-1**，别选标着 Preview 的 SHA-256（双方 Git 都要开实验支持，坑多）
5. Create repository

建完先核对远端地址和本地是否一致：

```powershell
git remote add origin https://github.com/<用户名>/<仓库名>.git; git remote -v
```

---

## 7. 推送

### 7.1 先解决代理（国内环境十有八九卡在这）

**症状**：浏览器能开 github.com，但 `git push` 报
`fatal: unable to access 'https://github.com/...': Recv failure: Connection was reset`。

**根因**：git（走 curl）**不读 Windows 系统代理**（注册表 `ProxyEnable/ProxyServer`），也不认你只在 GUI 里设的代理，于是直连被重置；浏览器则是自动读系统代理的。

**诊断**：

```powershell
$ie=Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings'
"ProxyEnable=$($ie.ProxyEnable) Server=$($ie.ProxyServer)"      # 例如 127.0.0.1:10808
Get-Process -EA SilentlyContinue | Where-Object {$_.ProcessName -match 'clash|v2ray|xray|mihomo|sing-box|Netch|FlClash|Hiddify|trojan|naive'} | Select-Object ProcessName,Id
"env: HTTPS_PROXY=$env:HTTPS_PROXY ALL_PROXY=$env:ALL_PROXY"
```

常见本地 HTTP 代理端口：v2rayN **10808**（SOCKS 10809）、Clash **7890**、其他 1080 / 8888 / 33210。

**先临时试，确认能通再持久化**：

```powershell
git -c http.proxy=http://127.0.0.1:10808 -c https.proxy=http://127.0.0.1:10808 push -u origin main
```

通了之后写进本仓库（只对当前仓库生效，不污染全局）：

```powershell
git config --local http.proxy  http://127.0.0.1:10808
git config --local https.proxy http://127.0.0.1:10808
```

副作用：代理进程没开时 git 会改报 `Failed to connect to 127.0.0.1 port 10808`；临时取消用
`git config --local --unset http.proxy`（`--unset https.proxy` 同理）。

### 7.2 凭据与 2FA

- GitHub **早已禁止用账号密码走 HTTPS 推送**，必须靠 Git Credential Manager（弹窗/浏览器授权）、PAT 或 SSH 密钥。
- 优先相信 **GCM**：Windows 凭据管理器里若已存过 GitHub 授权（推过其他仓库），push 会**静默通过、不弹窗**，这是最省事的情况。
- 弹 2FA 时：`Use passkey` 只在曾在本机注册过通行密钥才可用；否则点 **More options** → 选 SMS / 身份验证器 App / GitHub Mobile 推送 / recovery code。全都不可用就走 `Need another way to authenticate?` 或邮箱重置密码。
- 想要长期免登录又不想依赖浏览器：**SSH 密钥**（`ssh-keygen -t ed25519` → 公钥贴到 Settings → SSH keys → 远端改成 `git@github.com:...`），或 **fine-grained PAT**（只勾目标仓库、Content 读写，用完删）。

### 7.3 别被 PowerShell 的假报错骗了

git 把进度信息写到 **stderr**，PowerShell 会把它染成红色 `NativeCommandError` 并把 ExitCode 记成 1。**判断成败看输出里有没有 `* [new branch] main -> main` / `Everything up-to-date`，不要看红色和退出码。**

---

## 8. 验证（推完必须做，别只信一次成功）

```powershell
git status -sb                                   # 应为 ## main...origin/main，无 ahead/behind
git ls-remote --heads origin                     # 远端 SHA 应等于 git log --oneline -1 的 SHA
```

公开接口复核（无需登录，能确认网页端真实状态）：

```powershell
Invoke-RestMethod https://api.github.com/repos/<用户名>/<仓库名> |
  Select-Object full_name, visibility, default_branch, @{n='license';e={$_.license.spdx_id}}, language, pushed_at
```

再抽查换行符（见 §3 末尾）和文件数，然后浏览器打开仓库页面看 README 渲染。

---

## 9. 常见报错对照表

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `Recv failure: Connection was reset` | git 不走系统代理 | §7.1 配 `http.proxy` |
| `repository not found` | 仓库没建 / 名字大小写错 / remote 地址错 | 核对 `git remote -v` 与网页地址栏 |
| `rejected ... (fetch first)` | 建仓库时勾了 README/gitignore/license | `git pull origin main --rebase --allow-unrelated-histories` 再 push；或网页删掉该仓库重建 |
| `fatal: unable to auto-detect email address` | 没配身份 | §5 的 `git config --local` |
| `Permission denied (publickey)` | 远端是 SSH 地址但没配密钥 | 改回 HTTPS，或装 ed25519 公钥 |
| `remote: Support for password authentication was removed` | 拿账号密码当 HTTPS 口令 | 用 GCM 弹窗 / PAT / SSH |
| 红色 `NativeCommandError` + ExitCode 1 | PowerShell 把 stderr 当错误 | 看 §7.3，按输出内容判定 |
| 克隆后 `.sh` 在设备上执行报 `$'\r'` | 缺 `.gitattributes` | §3 补上后 `git rm -r --cached . ; git add -A` 重提 |
| 单文件 >100MB 被拒 | GitHub 硬限制 | 二进制走 Releases 附件，别塞进 git |

---

## 10. 发布 Release（带二进制包）

发布包（zip / apk）**不要进 git 历史**：一旦提交，即使后续删掉，历史里的 blob 仍永久占空间且无法真正清除（除非重写历史）。正确位置是 **Releases**（单附件上限 100 MB）。

### 10.1 两种做法

- **手工**：网页 *Releases → Draft a new release* → tag 填 `v<版本>` → 把 zip 拖进附件区
- **纯命令行**（可重复执行，推荐）：从 Windows 凭据管理器取 token 调 REST API，建 release + 传附件一气呵成。
  现成脚本：**`Dev/tools/gh_release.ps1`**（已入库）。改开头 8 个变量就能用于其他项目；
  重复执行安全（先探测同 tag 的 release，存在则复用，不重复建）
- 只想要 tag：`git tag v<版本>; git push origin v<版本>`（仓库级代理已生效，直接推）

### 10.2 上传前必做两项核对

```powershell
# a) 包必须是当前代码的产物：zip 时间晚于源码最后改动时间，且 git status 干净
Get-ChildItem Dev\release | Select-Object Name,LastWriteTime
Get-ChildItem <源码目录> -Recurse -File | Sort-Object LastWriteTime -Desc | Select-Object -First 5
# b) 包内容真的对
Add-Type -A System.IO.Compression.FileSystem
([IO.Compression.ZipFile]::OpenRead("<zip>")).Entries | Select-Object -First 8 -Expand FullName
```

**发布说明别照抄过期日志**：先确认版本线对得上。本项目 `Dev/tools/UPDATE.md` 停在 v0.2.2，而实际已 0.3.1，
准确来源是随包的 `Dev/tools/Updata.txt`（每版跟着发布走的那份）。先核对再写，否则 release notes 全是错的。

### 10.3 PowerShell 调 GitHub API 的四个坑（本次实际踩到）

1. **`Get-Content -Raw` 不能直接喂 `ConvertTo-Json`** —— 它返回的字符串带 `PSPath`/`PSDrive` 等附加属性，
   会被序列化成 `{"value":…,"PSPath":…}` 对象，GitHub 直接返 422 `Invalid request. For 'properties/body'`。
   改用：`$txt = [IO.File]::ReadAllText($path, [Text.Encoding]::UTF8)`
2. **中文正文必须送 UTF-8 字节**：`-Body ([Text.Encoding]::UTF8.GetBytes($json))` 配
   `-ContentType 'application/json; charset=utf-8'`，否则乱码。
3. **脚本文件本身保持纯 ASCII**。PowerShell 5.1 读无 BOM 的 `.ps1` 会按 ANSI 解，里面的中文全变乱码；
   需要中文的内容（release 正文）单独放一个 UTF-8 的 `.md` 文件读进去。
4. **每个请求都要带 `-Proxy 'http://127.0.0.1:<端口>'`** —— 跟 git 同理，`Invoke-RestMethod` 也不会自动用系统代理。

其他要点：

- 取 token 不弹窗：`("protocol=https`nhost=github.com`n`n" | git credential fill)`，只取 `password=` 那行，
  **绝不输出它**（打印长度即可）。推过一次的机器上凭据已存，`git credential fill` 不弹窗直接返回
- 先 `GET /releases/tags/<tag>` 探测，存在就复用，避免脚本重跑报“already exists”
- 附件名里的空格会被 GitHub 规范化成点号：`MuMuVideo-H700 v0.3.1.zip` → `MuMuVideo-H700.v0.3.1.zip`
- 创建 release 会在远端自动打 tag，本地补一句 `git fetch --tags`
- 未认证访问 `api.github.com` 很容易撞 rate limit（共享代理出口 IP 尤其），验证要么带 token，要么直接看网页

---

## 11. 安全清单（每次推新仓库前过一遍）

- [ ] **不要把账号密码发到对话里**。已经发过的，提醒用户改密码；助手侧绝不写入记忆、笔记或任何文件。
- [ ] 提交邮箱用 noreply，不暴露真实邮箱
- [ ] 扫过 token / 私钥 / 内网 IP / 口令，并就把「哪些会公开」明确告知用户
- [ ] 只写仓库级 git 配置，不动全局配置；动了要说清怎么回滚
- [ ] 不 `--force` 推 main，除非用户明确同意（会覆盖远端历史）
- [ ] 不改用户的项目源码来「凑」推送，只做仓库层面的事
- [ ] 推完做 §8 验证，别口头宣布成功

---

## 12. 最短命令序列（熟手版）

```powershell
cd <项目根>
git init -b main
# 先建好 .gitignore / .gitattributes / README / LICENSE，并配好 --local 身份
git add -A
git commit -m "Initial commit: <项目> v<版本>"
git remote add origin https://github.com/<用户名>/<仓库名>.git
git config --local http.proxy  http://127.0.0.1:10808
git config --local https.proxy http://127.0.0.1:10808
git push -u origin main
git status -sb; git ls-remote --heads origin
```
