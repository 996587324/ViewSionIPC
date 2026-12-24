# 视觉训练平台宝塔 HTTPS 手动配置与更新

适用于 Windows 宝塔 Nginx。当前平台入口为 `https://10.148.75.230/`。

## 1. 当前配置

| 项目 | 路径或地址 |
| --- | --- |
| Vue 前端项目 | `D:/项目/视觉/deep-vision-system` |
| 前端构建产物 | `D:/项目/视觉/deep-vision-system/dist` |
| 宝塔网站根目录 | `D:/deploy/vision-platform/web` |
| 宝塔站点配置 | `D:/BtSoft/nginx/conf/vhost/10.148.75.230.conf` |
| Python 后端项目 | `D:/项目/视觉/deep-vision` |
| Python 后端本机地址 | `http://127.0.0.1:8000` |
| HTTPS 健康检查 | `https://10.148.75.230/vision-api/health` |

HTTPS 请求到达 Nginx 后，页面和静态资源从 `web` 目录读取，`/vision-api/` 请求转发给 Python。发布后访问 HTTPS 地址即可，无需启动 Vite 开发服务。

## 2. 日常更新前端

从前端项目目录构建。首次安装或依赖变更时，先运行 `pnpm install --frozen-lockfile`。

```powershell
Set-Location -LiteralPath 'D:/项目/视觉/deep-vision-system'
pnpm build
if ($LASTEXITCODE -ne 0) { throw '前端构建失败，停止发布' }
```

站点根路径部署使用 `.env.production` 中的 `VITE_BASE_URL = /`。构建后将 `dist` **目录内的内容**放到宝塔网站根目录。发布后目录应如下。

```text
D:/deploy/vision-platform/web/
  index.html
  assets/
  favicon.ico
  runtime-config.js
```

可用下列 PowerShell 命令发布。它备份旧首页，先复制静态资源，再替换首页。已有的 `runtime-config.js` 会保留。如需更新运行时设置，单独核对并更新该文件。

```powershell
$source = 'D:/项目/视觉/deep-vision-system/dist'
$target = 'D:/deploy/vision-platform/web'
$newIndex = Join-Path $source 'index.html'
$oldIndex = Join-Path $target 'index.html'
if (-not (Test-Path -LiteralPath $newIndex -PathType Leaf) -or
    -not (Test-Path -LiteralPath (Join-Path $source 'assets') -PathType Container)) {
    throw '缺少构建产物，请先执行 pnpm build'
}

New-Item -ItemType Directory -Force -Path $target -ErrorAction Stop | Out-Null
if (Test-Path -LiteralPath $oldIndex -PathType Leaf) {
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
    $backup = "D:/deploy/vision-platform/index.$stamp.bak"
    Copy-Item -LiteralPath $oldIndex -Destination $backup -ErrorAction Stop
    Write-Host "首页备份 $backup"
}

robocopy $source $target /E /XF index.html runtime-config.js /R:2 /W:1
if ($LASTEXITCODE -ge 8) { throw '静态资源复制失败，停止替换首页' }

$runtime = Join-Path $target 'runtime-config.js'
if (-not (Test-Path -LiteralPath $runtime -PathType Leaf)) {
    Copy-Item -LiteralPath (Join-Path $source 'runtime-config.js') -Destination $runtime -ErrorAction Stop
}
Copy-Item -LiteralPath $newIndex -Destination $oldIndex -Force -ErrorAction Stop
```

这次问题的修复就是把正确的 `dist/index.html` 放到 `web/index.html`。当时已核对 197 个构建资源与站点文件一致，旧欢迎页备份在 `D:/deploy/vision-platform/index.nginx-welcome.20261130-162719-770.bak`。日常只更新静态文件时，直接刷新页面即可。

## 3. 首次配置或迁移站点

1. 宝塔进入 **网站 → 添加站点**，创建静态网站。站点地址填写 `10.148.75.230`，根目录填写 `D:/deploy/vision-platform/web`，PHP 选择纯静态。
2. 在站点的 **SSL** 设置中添加覆盖该 IP 的证书和私钥。当前已有 `D:/deploy/vision-platform/certs/vision.pem` 和 `D:/deploy/vision-platform/certs/vision-key.pem`。宝塔保存后可将它们放到自己的证书目录，以站点配置中的路径为准。
3. 打开该站点的 **配置文件**，在现有 `server { ... }` 内核对以下三项。对已有的指令直接修改，`location` 也放在同一个站点的 `server` 内。

```nginx
server_name 10.148.75.230;
root D:/deploy/vision-platform/web;
index index.html;
```

4. 在同一个 `server` 内加入或核对 `/vision-api/` 代理。按当前项目的配置，`proxy_pass` 目标末尾保留无斜杠的写法，以便后端收到 `/vision-api/` 前缀。

```nginx
location ^~ /vision-api/ {
    proxy_pass http://127.0.0.1:8000;
    proxy_http_version 1.1;
    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";

    proxy_read_timeout 3600s;
    proxy_send_timeout 3600s;
    client_max_body_size 5121m;
    client_body_timeout 3600s;
    proxy_request_buffering off;
    proxy_buffering off;
}
```

上传许可仍受平台后端的限制。上面的代理段同时支持实时识别的 WebSocket 转发。[Nginx proxy_pass 官方说明](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_pass)

5. 保存并让宝塔重载 Nginx。若手动使用 PowerShell，先测试配置，成功后再重载。[Nginx Windows 官方说明](https://nginx.org/en/docs/windows.html)

```powershell
Set-Location -LiteralPath 'D:/BtSoft/nginx'
.\nginx.exe -t -p 'D:/BtSoft/nginx/'
if ($LASTEXITCODE -eq 0) {
    .\nginx.exe -s reload -p 'D:/BtSoft/nginx/'
}
```

手机第一次使用 mkcert 签发的证书时，需要安装并信任签发它的 `rootCA.pem`。在签发证书的电脑上运行 `mkcert -CAROOT` 查看根证书所在目录。只分发 `rootCA.pem`，根证书私钥留在签发电脑。更换 IP 时，证书也要覆盖新 IP。[mkcert 官方说明](https://github.com/FiloSottile/mkcert)

## 4. 启动和验证

Python 服务未运行时，在后端项目目录启动。已有服务需更新代码时，可用同项目的 `npm run restart:backend:win`。

```powershell
Set-Location -LiteralPath 'D:/项目/视觉/deep-vision'
npm run start:backend:win
```

| 检查 | 预期结果 |
| --- | --- |
| `http://127.0.0.1:8000/health` | 在服务器上访问，返回 `healthy` |
| `https://10.148.75.230/vision-api/health` | 通过 HTTPS 代理返回 `healthy` |
| `https://10.148.75.230/` | 打开“视觉训练平台”登录页 |
| 手机通过 HTTPS 打开工作台并启动实时取景 | 浏览器允许相机后显示取景画面 |

## 5. 常见问题和回退

| 现象 | 检查方法 |
| --- | --- |
| 显示 `Welcome to nginx!` | 先检查宝塔站点根目录，再打开该目录的 `index.html` 查看标题。若文件仍是欢迎页，替换为 `dist/index.html`，然后按 `Ctrl + F5` 刷新。 |
| 页面白屏或静态资源 404 | 打开浏览器开发者工具的“网络”面板，核对 `index.html` 引用的 `/assets/` 文件在站点目录中是否存在。重新发布同一次构建的静态资源和首页。 |
| `/vision-api/health` 返回 404 | 查看站点 `server` 内的 `location ^~ /vision-api/`，核对 `proxy_pass` 末尾。 |
| `/vision-api/health` 返回 502 | 在服务器上检查 `http://127.0.0.1:8000/health`，必要时启动 Python 后端。 |
| 提示 `location directive is not allowed here` | 把 `location` 移到站点的 `server { ... }` 内，重新运行 `nginx -t`。 |
| 手机提示证书不受信任 | 核对证书是否覆盖当前 IP，并确认手机已信任签发证书的 mkcert 根证书。 |

需要回退前端时，可将发布前备份的首页复制回 `web/index.html`。上面发布命令保留旧资源，旧首页引用的资源仍在时可直接恢复。若旧资源已经清理，需要同时恢复相应版本的构建产物。

修改站点配置前可先备份 `10.148.75.230.conf` 到 `D:/deploy/vision-platform/`，例如命名为 `nginx-site-before-change.bak`。配置修改失败时，恢复备份，测试成功后再重载。站点错误日志位于 `D:/BtSoft/wwwlogs/10.148.75.230.error.log`。
