#!/bin/bash
# 不打包、直接从源码运行时，在麒麟上执行一次，安装依赖。
#   bash packaging/install_deps.sh
set -e
cd "$(dirname "$0")/.."
sudo apt install -y python3-pyqt5 python3-pip
if ls packaging/wheels/*.whl >/dev/null 2>&1; then
    python3 -m pip install --user --no-index --find-links packaging/wheels "PyMuPDF>=1.24,<1.28" fonttools
else
    python3 -m pip install --user "PyMuPDF>=1.24,<1.28" fonttools
fi
python3 -c "import fitz, PyQt5.QtWidgets; print('依赖安装完成，PyMuPDF', fitz.VersionBind)"
echo "运行：python3 main.py"
