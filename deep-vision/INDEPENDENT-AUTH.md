# 视觉平台独立登录与权限

前端 `deep-vision-system` 沿用现有框架。Python 同时提供身份管理和视觉业务，不再需要 calmadmin 的服务地址、共享身份库、JWT 密钥或应用票据。

## 启动与登录

Windows 下在 `deep-vision` 目录执行：

```powershell
npm run restart:backend:win
```

前端在 `deep-vision-system` 目录执行 `npm run dev`，当前入口为 `http://localhost:3009/`，Swagger 代理地址为 `http://localhost:3009/vision-api/docs`。直接访问 Python 时为 `http://localhost:8000/docs`。

- 已有 Python 本地账号：首次迁移保留账号和原密码，不使用 calmadmin 的密码。管理员首次登录后应修改旧弱密码。
- 全新数据库：账号为 `admin`。首次启动可通过 `ADMIN_PASSWORD` 指定至少 12 位的密码；没有指定时自动生成，保存在数据库同目录的 `admin-initial-password.txt` 中。修改密码后删除此文件。
- 设置 `ADMIN_PASSWORD` 只影响初始化，不会覆盖已有账号密码。
- 登录后进入原有工作台。前端只保存界面状态和请求标记，密码不保存到浏览器，实际登录凭据由 Python 的 HttpOnly Cookie 保存。
- 开发和部署均应让网页和 `/vision-api` 使用同一入口；HTTPS 部署设置 `COOKIE_SECURE=true`。

## 用户、角色与菜单

进入“系统管理”使用用户、角色、菜单三个页面。个人中心仍支持头像和修改密码。

- 用户可创建、编辑、启用、停用、重置密码和删除，并可分配多个角色。
- 内置管理员、标注人员、训练人员、审核与发布人员、只读人员；迁移的本地操作员使用兼容角色。
- 管理员角色不可删除或改写其内置权限；至少保留一名已启用的管理员，不能删除自己。
- 自定义角色分别设置操作权限和可见菜单。多角色权限取并集。用户管理员不能授予高于自身的权限。
- 菜单支持名称、图标、排序和启用状态。工作台是固定首页，不能停用。新增业务页面需要开发注册到服务端菜单目录及前端组件目录，不允许通过页面填写任意组件路径。
- 菜单显示变化在重新登录后更新。接口始终按当前权限校验，隐藏菜单不会撤销接口权限。
- 视觉管理员 `VisionAdmin` 管理视觉业务；账号、角色、菜单使用独立的 `SystemUsers`、`SystemRoles`、`SystemMenus` 权限。
- `/vision-api/auth/audit` 供拥有 `SystemAudit` 权限的账号查询最近操作记录。

停用、删除、密码重置或用户角色调整会撤销该账号的会话。修改角色的权限在下一次请求生效，已建立的视频连接最多 15 秒重新核对一次；前端定期更新当前权限。

## 已有数据迁移

第一次切换会在数据库同目录生成 `platform.before-independent-auth.db` 备份（数据库自定义名称时前缀相应变化）。使用 SQLite 在线备份，包含 WAL 已提交数据。之后不会反复覆盖备份。

业务数据库中的数据集、模型、训练、工位和发布数据不删除。旧本地账号保留 `local:原用户名` 的草稿归属；从本机 `platform_sessions` 缓存识别出的旧后台用户，以停用账号导入，保留 `platform:旧用户编号` 的标注、调试和监控配置归属，原图不需要移动。

同名账号不会自动合并。如果旧后台账号与本地账号重名，导入名称增加 `-legacy-...` 后缀。管理员应在用户管理中通过“旧用户编号”核对，再设置密码、角色并启用。旧后台密码和旧访问票据不再用于登录。

如果旧用户不在本机缓存中，可以在 `backend` 目录明确导入：

```powershell
../.venv/Scripts/python.exe manage_identity.py import-legacy 新账号名称 旧用户编号
```

该命令只创建停用账号，不连接旧后台，不把同名用户自动绑定。导入后通过用户管理设置密码、角色和启用状态。

忘记独立账号密码时，在本机交互重置：

```powershell
../.venv/Scripts/python.exe manage_identity.py reset-password admin
```

新密码通过交互输入，不放入命令行。重置密码会撤销会话，保留原有角色与启用状态。

## 接口与上位机

```text
POST   /vision-api/auth/login
GET    /vision-api/auth/me
POST   /vision-api/auth/logout
POST   /vision-api/auth/password
GET    /vision-api/navigation
GET/POST/PUT/DELETE /vision-api/system/users[/{id}]
GET/POST/PUT/DELETE /vision-api/system/roles[/{id}]
GET/PUT /vision-api/system/menus[/{id}]
GET/POST /vision-api/profile/avatar
```

用户权限由 Python 校验，直接访问不带 `/vision-api` 前缀的同名接口同样受权限约束。旧 `/auth/platform-session` 已关闭，旧后台 Cookie、JWT 均不能取得网站权限。

上位机继续使用工位独立凭据访问 `/edge/device/*`，下载 ONNX、同步配方、上传图片。设备凭据不能用于网站管理接口，网站登录会话也不能代替工位凭据。

开发代理和 Nginx 只需配置 Python 的 `/vision-api`，不再转发旧 `/api`、`/mcp` 或管理后台 WebSocket。

## 验证

```powershell
# deep-vision/backend
../.venv/Scripts/python.exe -m unittest discover -s tests -q

# deep-vision-system
node tests/full-admin-routing.mjs
node tests/user-avatar.mjs
node --test tests/visual-workspace.test.mjs tests/annotation-workspace.test.mjs tests/annotation-page-persistence.test.mjs
npm run build
```

回归覆盖独立登录、接口权限、会话撤销、活动视频连接失效、菜单持久化、头像、历史身份迁移、设备隔离，以及现有标注和视觉业务。
