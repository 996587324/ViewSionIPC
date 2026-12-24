# 视觉训练平台接入

Web 入口使用本项目的登录、工作台和权限管理。工作台的“视觉训练”菜单包含数据集、标注、训练、模型中心、推理、工位与样本复核。Python API、计算进程、历史数据和工位凭证仍由 deep-vision 管理。

## 本地启动

1. 启动管理后台 API。默认地址是 http://localhost:8087/。它需要提供后台原有的登录、票据兑换、菜单接口以及 GET /api/UserInfo/GetUserInfo。
2. 在 deep-vision 根目录启动 Python API 和计算进程。Windows 如果已配置本机 SQL 直连，会自动读取仅当前 Windows 用户可解密的凭据。

   ```powershell
   npm.cmd run start:backend:win
   ```

   身份配置变更需要重启 Python API。只有 API 而没有计算进程时，训练、视频抽帧和 ONNX 导出不会被消费。用 /vision-api/ready 检查运行状态。

3. 在 deep-vision-system 根目录运行 pnpm install --frozen-lockfile 和 pnpm dev。前端默认监听 3006，Python 默认监听 8000。若 3006 已占用，使用 pnpm exec vite --port 3007 --strictPort。
4. 在后台登录。管理员可在“角色管理 → 菜单与视觉权限”中给角色分配下表权限。后台的 GetUserInfo 需要返回实际生效的 permissionKeys。使用角色模板的账号应在后台生效的授权来源中配置对应权限，授权后重新登录查看菜单。

## 角色权限

| 权限键         | 对应能力                                              |
| -------------- | ----------------------------------------------------- |
| VisionRead     | 查看视觉数据、任务和工位；下载数据集、模型和导出产物  |
| VisionAnnotate | 上传数据集、视频抽帧、AI 辅助标注、保存或提交现场样本 |
| VisionTrain    | 提交和停止训练                                        |
| VisionInfer    | 单图、批量、视频及实时推理                            |
| VisionExport   | 提交和停止模型导出                                    |
| VisionReview   | 独立审核样本、用已审核样本生成数据集                  |
| VisionPublish  | 发布 ONNX 版本、分配或回滚工位模型                    |
| VisionAdmin    | 所有视觉权限，含删除数据或模型、管理工位与凭证        |

任何视觉权限都会包含查看权限。现有超级管理员 R_SUPER 或持有 * 权限的账号具有全部视觉权限。页面和 Python 接口分别检查权限。新标注修订记录后台用户 ID，旧标注仍按账号名比较，以禁止自审。历史账号改名时应核对原标注人归属。

## 部署与工位兼容

- 管理接口仍使用 /api/。部署配置把 /vision-api/ 原样转发至 Python，包含 WebSocket、图片和下载。代理需保留原始 Host 和端口，IIS 使用 ARR 和 WebSocket 功能。对外使用 HTTPS 时设置 COOKIE_SECURE=true。
- SQL 直连使用 `VISION_PLATFORM_AUTH_SOURCE=sql`。向 Python API 注入 `VISION_PLATFORM_SQL_HOST`、`VISION_PLATFORM_SQL_PORT`、`VISION_PLATFORM_SQL_DATABASE`、`VISION_PLATFORM_SQL_USER` 和 `VISION_PLATFORM_SQL_PASSWORD`。数据库账号仅授予授权查询所需列的 SELECT 权限。生产连接应使用实时校验撤权状态的数据库。
- Python 使用 `VISION_PLATFORM_JWT_ISSUER`、`VISION_PLATFORM_JWT_AUDIENCE`、`VISION_PLATFORM_JWT_KEY` 本地验证 A 系统令牌。当前统一后台使用对称签名，密钥通过服务的保密配置注入。Python 用会话 ID 和用户 ID 查询授权，续期或访问视觉接口时重新查库。工位设备凭证独立校验。
- 当前视觉接口使用共享数据范围，SQL 直连只接受拥有全范围授权的账号。按工位隔离的账号需要在视觉接口实现资源过滤后接入。
- 使用原身份接口的环境可设置 `VISION_PLATFORM_AUTH_SOURCE=http` 和 `VISION_PLATFORM_USERINFO_URL`。两种方式都使用限定在 /vision-api 的短时 HttpOnly Cookie。
- Swagger 使用新站点的 /vision-api/docs。Python 直接访问的 /docs 及原站点接口仍可使用。
- 上位机继续访问原 API 地址下的 /edge/device/*，无需改设备凭证或配方。保持现有数据库、模型、数据集、训练运行目录、导出目录和工位文件的挂载。集成入口不会另建业务数据库。
- ONNX 发布仍经过工位的模型合同检查。分配后，上位机下载并试跑，由现场选择是否启用。回传原图经人工标注、独立审核后可以生成训练数据集。
