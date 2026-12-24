# VisionIPC

- [deep-vision](deep-vision/) 包含 Python 视觉服务、训练任务、配套界面和部署脚本。参见[部署说明](deep-vision/DEPLOYMENT.md)。
- [deep-vision-system](deep-vision-system/) 包含 Vue 管理前端。参见[视觉平台集成说明](deep-vision-system/VISION-INTEGRATION.md)。

## 配置

在各项目目录中复制所需的 `.env*.example` 文件，去掉文件名末尾的 `.example`。首次启动后端前设置 `ADMIN_PASSWORD`，前端按部署环境填写 `VITE_LOCK_ENCRYPT_KEY` 和服务地址。前端构建变量会暴露给浏览器，请勿使用服务端密钥。

模型权重、现场数据和打包产物需另行准备。
