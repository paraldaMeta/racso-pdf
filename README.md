# Racso PDF

**把窗口留给文档。** Racso PDF 是一款面向 Apple Silicon Mac 的无边框 PDF 阅读与编辑器。打开文件即可上下连续阅读。鼠标移到顶部，显示导航栏。靠近右边缘，展开编辑工具。移开后，两栏自动收起。

A borderless PDF reader and editor for macOS with continuous scrolling, edge-triggered toolbars and an optional on-device AI assistant.

## 使用

| 操作 | 用法 |
| --- | --- |
| 打开文件 | 拖入 PDF 或按 ⌘O |
| 翻页与定位 | 上下滚动，或点击顶部页码跳转 |
| 查找 | ⌘F |
| 编辑 | 靠近右边缘或按 ⌘E，悬停图标查看名称 |
| 返回阅读 | Esc |
| 另存副本 | ⌘S，选择新文件名 |

右侧可直接选择替换文字、段落排版、插入文字、插入图片、编辑图片、链接、水印和裁剪。批注、绘图和页面管理可展开，其他功能在「更多」中。

## 功能与边界

- **文档编辑** · 修改文字与图片、标记重点、添加手写签名、填写标准 AcroForm 表单。段落在原区域内重排，缺少字体时排版可能变化。
- **页面整理** · 缩略图排序、提取、旋转、合并、压缩、页码和文档比较。
- **格式转换** · 导入图片和 Office 文件，导出 Word、Excel、PowerPoint 和 PNG。复杂表格、扫描件和多栏版式需人工复核。
- **文字识别** · 需要 Tesseract 及 eng、chi_sim、chi_tra 语言包。Office 导入需要 LibreOffice。
- **本机问答与翻译** · 使用 Apple Foundation Models，需要受支持的设备、系统语言及已启用的 Apple 智能。请核对生成内容。

建议保留原件。分享经过涂黑或清理的文件前，请逐页检查图像、隐藏文字与附件。手写签名仅用于呈现签名外观。

## 从源码启动

参考环境为 Apple Silicon、macOS 26、Python 3.12，以及包含 Foundation Models 的 Swift 工具链和 macOS 26 SDK。仅运行阅读与编辑界面可跳过 Swift 编译，此时 AI 功能不可用。

```sh
git clone https://github.com/paraldaMeta/racso-pdf.git
cd racso-pdf
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
swiftc -parse-as-library ai.swift -o assist
python main.py
```

在项目根目录执行 `bash build.sh` 生成 `release-rail/Racso PDF.app`。构建脚本使用本地临时签名，未经过 Apple 公证。默认打开方式由用户在访达中设置。

## 回归测试

激活虚拟环境后，在 macOS 图形会话中运行以下命令。前两项使用合成文档检查 120 页连续滚动、跨页标注和工具栏交互。最后一项覆盖 28 个功能入口，需要上述外部依赖和本地 AI 助手。

```sh
mkdir -p review/rail
python main.py --scroll-test
python main.py --rail-test
QT_QPA_PLATFORM=offscreen python audit.py
```

测试使用样本文档和程序化输入，部分对话框由测试自动填写。第三方依赖各自适用其许可条款。
