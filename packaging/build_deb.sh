#!/bin/bash
# 在银河麒麟（或其他 Debian 系 Linux）上执行，打出 .deb 安装包。
#   bash packaging/build_deb.sh
# 机器不能上网时，先把 PyMuPDF、fonttools 的安装包放进 packaging/wheels/
# （在 Windows 上用 packaging/download_wheels.ps1 下载）。
set -e
cd "$(dirname "$0")/.."

VERSION="${VERSION:-1.0.2}"
ARCH="$(dpkg --print-architecture)"
PKG=pdf-edit
ROOT="build/${PKG}_${VERSION}_${ARCH}"
APPDIR="$ROOT/opt/pdf-edit"

echo "==> 准备目录 $ROOT"
rm -rf "$ROOT"
mkdir -p "$ROOT/DEBIAN" "$APPDIR" "$ROOT/usr/bin" "$ROOT/usr/share/applications" \
         "$ROOT/usr/share/icons/hicolor/256x256/apps" "$ROOT/usr/share/icons/hicolor/scalable/apps"

echo "==> 复制程序"
cp -r main.py app LICENSE "$APPDIR/"
find "$APPDIR" -name "__pycache__" -prune -exec rm -rf {} +

echo "==> 安装 PyMuPDF、fonttools 到 $APPDIR/lib"
if ls packaging/wheels/*.whl >/dev/null 2>&1; then
    python3 -m pip install --no-index --find-links packaging/wheels --target "$APPDIR/lib" "PyMuPDF>=1.24,<1.28" fonttools
else
    python3 -m pip install --target "$APPDIR/lib" "PyMuPDF>=1.24,<1.28" fonttools
fi
rm -rf "$APPDIR/lib/bin"

echo "==> 检查依赖能否加载"
PYTHONPATH="$APPDIR/lib" python3 -c "import fitz; print('PyMuPDF', fitz.VersionBind)"
python3 -c "import PyQt5.QtWidgets" 2>/dev/null || echo "提示：本机没装 python3-pyqt5，安装 .deb 时 apt 会按依赖自动安装。"

cat > "$ROOT/usr/bin/pdf-edit" <<'SH'
#!/bin/sh
exec /usr/bin/python3 /opt/pdf-edit/main.py "$@"
SH
chmod 755 "$ROOT/usr/bin/pdf-edit"

cp packaging/pdf-edit.desktop "$ROOT/usr/share/applications/"
cp packaging/pdf-edit.png "$ROOT/usr/share/icons/hicolor/256x256/apps/pdf-edit.png"
cp packaging/pdf-edit.svg "$ROOT/usr/share/icons/hicolor/scalable/apps/pdf-edit.svg"

# 统一权限：目录 755，文件 644，启动脚本可执行
find "$ROOT" -type d -exec chmod 755 {} +
find "$ROOT" -type f -exec chmod 644 {} +
chmod 755 "$ROOT/usr/bin/pdf-edit"

SIZE="$(du -sk "$ROOT" | cut -f1)"
cat > "$ROOT/DEBIAN/control" <<CTRL
Package: $PKG
Version: $VERSION
Section: office
Priority: optional
Architecture: $ARCH
Depends: python3 (>= 3.6), python3-pyqt5
Installed-Size: $SIZE
Maintainer: internal <noreply@localhost>
Description: PDF editor (internal use)
 View, annotate, edit text, manage pages, sign, watermark and encrypt PDF files.
 Based on PyQt5 and PyMuPDF (AGPL).
CTRL

cat > "$ROOT/DEBIAN/postinst" <<'POST'
#!/bin/sh
set -e
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q /usr/share/applications || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q -f /usr/share/icons/hicolor || true
exit 0
POST
cp "$ROOT/DEBIAN/postinst" "$ROOT/DEBIAN/postrm"
chmod 755 "$ROOT/DEBIAN/postinst" "$ROOT/DEBIAN/postrm"

echo "==> 打包"
if dpkg-deb --help | grep -q -- "--root-owner-group"; then
    dpkg-deb --root-owner-group --build "$ROOT"
else
    fakeroot dpkg-deb --build "$ROOT"
fi
echo
echo "完成：$ROOT.deb"
echo "安装：sudo dpkg -i $ROOT.deb   （缺依赖时再执行 sudo apt -f install）"
