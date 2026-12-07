# 在 Windows 上执行，下载麒麟（ARM64）离线安装用的 PyMuPDF、fonttools 安装包，
# 下载到 packaging\wheels\，再把整个项目拷到麒麟上。
#   powershell -ExecutionPolicy Bypass -File packaging\download_wheels.ps1
# 麒麟上的 Python 版本可用 python3 --version 查看，默认 3.8。
param([string]$PythonVersion = "3.8")
$dest = Join-Path $PSScriptRoot "wheels"
New-Item -ItemType Directory -Force $dest | Out-Null
python -m pip download "PyMuPDF>=1.24,<1.28" fonttools `
    --platform manylinux2014_aarch64 --platform manylinux_2_17_aarch64 --platform manylinux_2_28_aarch64 `
    --python-version $PythonVersion --only-binary=:all: -d $dest
Get-ChildItem $dest
