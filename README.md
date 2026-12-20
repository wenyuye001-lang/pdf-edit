# PDF 编辑器

运行在银河麒麟 V10（飞腾 ARM64）上的 PDF 编辑软件，同时支持 Windows。基于 PyQt5 和 PyMuPDF（MuPDF 引擎）。

## 功能

| 类别 | 功能 |
| --- | --- |
| 阅读 | 连续滚动、缩放（Ctrl+滚轮、适合宽度、适合页面）、缩略图、页码跳转、全文搜索、最近打开的文件、拖入文件打开 |
| 批注 | 高亮、下划线、删除线、画笔、矩形、椭圆、箭头、直线、便签；选中后可移动、删除、改颜色、写说明。都是标准 PDF 批注，别的阅读器也能看到 |
| 页面 | 旋转、删除、插入空白页、插入图片页、插入其他 PDF、拖动缩略图调整顺序、合并多个 PDF、拆分、导出指定页 |
| 文字 | 在页面上添加文字（可选字体、字号、颜色），加好的文字框可以移动、缩放、修改、删除；修改或删除页面上原有的文字 |
| 签名与安全 | 手写签名或导入图片（印章），文字水印（角度、透明度、铺满），AES-256 密码（打开密码、权限密码），去掉密码 |
| 其他 | 所有修改都能撤销和重做（Ctrl+Z / Ctrl+Y） |

## 修改扫描件和图片文字

选择“修改文字”（E）。蓝框表示原生文字，绿框表示本机中英文 OCR 识别出的图片文字。
点击绿框，或直接拖框选择一行，核对识别结果和背景色，查看修改前后效果，再确认写入。
清空输入框可覆盖原字。新文字可以搜索和再次修改，Ctrl+Z 可撤销整次替换。
识别只处理当前页，结果仅在内存中缓存，不上传文件，也不会自动给整本 PDF 加文字层。

- Windows x64 在装有 7-Zip 的联网机器运行 `python packaging/prepare_windows_ocr.py`。
  将生成的 `build/ocr` 目录随程序一起保留即可离线运行。已有系统 Tesseract 可安装简体中文和英文模型后使用。
- 麒麟 ARM64 从 1.0.3 起内置 Tesseract 和简体中文、英文模型。源码运行可安装
  `tesseract-ocr tesseract-ocr-chi-sim tesseract-ocr-eng`。
- 无引擎也能拖框手动输入。原图像素仍可能被提取，**不能用于保密脱敏**。
  表格、印章或渐变底纹可能被覆盖，应缩小选区并仔细检查预览。

## 目录结构

```
main.py                 入口
app/
  main_window.py        主窗口、菜单、工具栏，各功能入口
  document.py           文档模型：打开、保存、撤销重做
  page_view.py          页面显示、缩放、坐标换算
  thumbnails.py         左侧缩略图
  fonts.py              中文字体查找、嵌入、映射表修正
  tools/                鼠标工具（选择、批注、画笔、文字、签名）
  ops/                  纯 PDF 操作，不依赖界面（页面、文字、水印、批注、加密、搜索、字体子集化）
  dialogs/              对话框
packaging/              麒麟打包脚本、菜单项、图标
  offline/              离线安装包：组件下载、打包脚本、启动脚本
tests/                  ops/ 的自动测试
```

## 在 Windows 上开发和运行

```
pip install -r requirements.txt
python main.py 文件.pdf
python -m pytest tests
```

## 在银河麒麟上安装（离线安装包，推荐）

`dist/pdf-edit_1.0.3_arm64.deb` 是给银河麒麟 V10 SP1（ARM64，飞腾、鲲鹏等）用的离线安装包，
运行需要的全部组件都在里面，**不需要联网，也不需要另外装任何软件**。[下载离线安装包和安装说明](https://github.com/wenyuye001-lang/pdf-edit/releases/tag/v1.0.3)。

安装包里带了什么：

| 位置 | 内容 |
|---|---|
| `/opt/pdf-edit/app`、`main.py` | 程序本身 |
| `/opt/pdf-edit/lib` | PyMuPDF 1.24.11、fonttools（aarch64，Python 3.8） |
| `/opt/pdf-edit/pyqt` | PyQt5 5.14（取自 Ubuntu 20.04 arm64） |
| `/opt/pdf-edit/runtime` | Python 3.8.10、Qt 5.12.8 运行库和插件（含 fcitx 中文输入法插件），取自 Ubuntu 20.04 arm64 |
| `/usr/bin/pdf-edit` | 启动脚本 |

启动脚本第一次运行时依次检测三种运行方式，选中第一种能用的并记住（`~/.cache/pdf-edit/mode-版本号`）：

1. `system`：系统已经装了 PyQt5，直接用系统的 Python 和 PyQt5；
2. `syspy`：系统有 Python 3.8 和 Qt5（麒麟 V10 SP1 默认就是这样），加上自带的 PyQt5，外观和输入法跟系统一致；
3. `bundled`：完全用自带的 Python、Qt、PyQt5，系统里什么都不需要。

都不行时会弹窗提示，检测过程写在 `~/.cache/pdf-edit/launch.log`。程序运行中出的错写在 `~/.cache/pdf-edit/error.log`。
排查用的命令：

```
pdf-edit --reset                     # 重新检测运行方式
PDF_EDIT_MODE=bundled pdf-edit       # 强制用某种方式
pdf-edit --python -c "import fitz"   # 用选中的运行环境执行 Python
```

“帮助 → 关于”里显示当前的运行方式和各组件版本。

### 重新打离线安装包

组件下载（在能上网的电脑上，Windows 也可以），下载到 `packaging/offline/vendor/`：

```
python packaging/offline/fetch_vendor.py
```

打包（任意 Linux，x86 的 WSL 也可以，需要 `dpkg-deb` 和 `python3`）：

```
bash packaging/offline/build_offline_deb.sh            # 生成 dist/pdf-edit_1.0.3_arm64.deb
VERSION=1.1.0 bash packaging/offline/build_offline_deb.sh
```

升级时直接安装新版本的 .deb 即可，会覆盖旧版本。

### 测试情况

在 x86 电脑上用 qemu 模拟 ARM64，搭了一个 Ubuntu 20.04 arm64 系统（麒麟 V10 SP1 的基础，Python 3.8.10、Qt 5.12.8 版本相同），
分别在“系统有 Python 没有 PyQt5”“系统没有 Python”“系统已装 PyQt5”三种情况下测试了：
`dpkg -i` 安装、自动选择运行方式、全部单元测试、真实 X 窗口下的界面操作（批注、复制、添加和修改中文文字、撤销重做、页面操作、保存）、
用 `pdf-edit 文件.pdf` 启动并截屏、卸载后不留文件。**没有在真实的麒麟和飞腾机器上测过**，麒麟自带的 UKUI 主题、安全中心可能有差异。

## 在银河麒麟上从源码运行（开发用）

```
bash packaging/install_deps.sh     # 需要能上网，或者先在 Windows 上执行 packaging\download_wheels.ps1
python3 main.py
```

`packaging/build_deb.sh` 打的是依赖系统 `python3-pyqt5` 的小安装包，适合有内网软件源的情况。

## 已知限制

- **修改原有文字**一次改一段同样式的文字，不会自动重新排版整段。改动后的文字宽度和原来不同时，可能和后面的文字重叠或留空。
- 原文用的是系统里有的字体（如宋体、黑体、仿宋_GB2312）时，修改后用同一个字体；没有时用同类字体代替（宋体类、黑体类、楷体类、仿宋类），英文用 Helvetica、Times、Courier。
- 图片文字按选区覆盖并写入新文字，字体和字号为估计值，手写、倾斜或模糊扫描件可能需要手动校正。
- 打开有密码的文件后，保存时会继续用你输入的密码加密；原来的权限密码程序拿不到，会改成和打开密码相同。
- 撤销功能每一步都保存一份完整文档，非常大的文件（几百 MB）编辑时会占较多内存。

## 技术要点

- **坐标**：PyMuPDF 的文字、批注、写字都用“未旋转”的页面坐标，屏幕显示的是旋转后的页面。`page_view.py` 里每页有一个 `pdf_space` 图层，变换矩阵就是页面旋转矩阵，工具直接用 PDF 坐标画预览。
- **中文字体**：Linux 上用 `fc-list` 查找中文字体，优先简体（SC）。`.ttc` 字体集合会先用 fontTools 取出其中一个字体再嵌入，不会把整个集合文件嵌进 PDF。
- **字符映射**：很多中文字体里几个字符共用一个字形（如“行”和兼容汉字、空格和不换行空格），写入后复制出来的字可能不对。`fonts.fix_tounicode` 把映射表改成只包含实际写入的字。
- **字体子集化**：保存时只保留用到的字，文件从几 MB 降到几十 KB。不同版本 PyMuPDF 的子集化各有问题，所以每次都核对子集化前后每页的文字，完全一致才采用，否则保持完整字体。
- **PyMuPDF 版本**：限定 `>=1.24,<1.28`。1.24.11（麒麟 Python 3.8）和 1.27 都测试过；2.x 会带入 onnxruntime 等大量依赖。
- 批注对象只弱引用所在的页面，使用批注时必须一直持有页面对象，否则会崩溃。

## 许可证

本项目以 [GNU Affero 通用公共许可证 v3.0](LICENSE)（AGPL-3.0）开源，因为它依赖的 PyMuPDF / MuPDF 采用 AGPL 许可。
可以自由使用、修改和分发；分发修改后的版本，或者把它作为网络服务提供给别人使用时，需要同样以 AGPL 公开源代码。

用到的开源组件：PyMuPDF / MuPDF（AGPL-3.0）、PyQt5（GPL-3.0）、Qt 5（LGPL-3.0）、fontTools（MIT）、Python（PSF）。
离线安装包里带的 Python、Qt、PyQt5 运行库取自 Ubuntu 20.04 的软件包，各自保留原有许可证。
