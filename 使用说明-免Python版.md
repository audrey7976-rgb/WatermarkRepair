# 免安装 Python 的 Windows EXE 云端构建说明

当前交付环境是 Linux，不能直接产出并验证 Windows 原生 EXE。为避免给你一个无法运行的假 EXE，项目已加入 GitHub Actions Windows 云端构建配置。

## 你只需要做一次云端构建

1. 登录 GitHub，创建一个新的空仓库（Repository）。
2. 解压本项目 ZIP，把里面的所有文件和 `.github` 文件夹上传到仓库根目录并提交。
   - 注意：`.github/workflows/build-windows.yml` 必须保留原路径。
3. 打开仓库的 **Actions** 页面。
4. 选择 **Build Windows EXE** 工作流，点击 **Run workflow**。
5. 等待构建完成，打开成功的运行记录，在页面底部 **Artifacts** 下载 `WatermarkRepair-Windows-x64`。
6. 解压下载的 Artifact，里面的 `WatermarkRepair.exe` 可在 Windows 10/11 x64 上双击运行，不需要用户另装 Python。

## 软件功能边界
- 当前程序支持手动框选固定矩形区域，并使用 OpenCV 修复。
- 视频对每一帧使用相同位置的矩形区域；会尝试保留原音频。
- 当前版本不具备自动检测或追踪移动水印的功能，也不是生成式 AI 修复。
- 处理效果取决于背景复杂程度；被遮挡的原始像素无法保证精确还原。

## 安全与兼容提示
- 仅处理你拥有或获授权修改的素材。
- Windows 首次运行时，Microsoft Defender 或 SmartScreen 可能显示未知发布者提示；这是未签名的个人构建程序。只有在你信任源代码时才选择继续运行。
- 本构建面向 Windows x64。若需要 ARM64 或代码签名发布版，需要另行配置。
