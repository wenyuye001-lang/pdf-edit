#!/bin/bash
# 打出离线安装包（arm64），在任意 Linux 上执行（x86 的 WSL 也可以），需要 dpkg-deb 和 python3。
#   python packaging/offline/fetch_vendor.py      # 先在能上网的电脑上下载组件
#   bash packaging/offline/build_offline_deb.sh   # 生成 dist/pdf-edit_版本_arm64.deb
set -e
cd "$(dirname "$0")/../.."
SRC="$(pwd)"
VERSION="${VERSION:-1.0.3}"
ARCH=arm64
MA=aarch64-linux-gnu
VENDOR="$SRC/packaging/offline/vendor"
OUTDIR="$SRC/dist"

[ -f "$VENDOR/debs/list.txt" ] || { echo "缺少 $VENDOR/debs，请先执行 fetch_vendor.py"; exit 1; }
ls "$VENDOR"/wheels/*.whl >/dev/null 2>&1 || { echo "缺少 $VENDOR/wheels，请先执行 fetch_vendor.py"; exit 1; }

WORK="$(mktemp -d /var/tmp/pdf-edit-build.XXXXXX)"
trap 'rm -rf "$WORK"' EXIT
RAW="$WORK/raw"
ROOT="$WORK/root"
APPDIR="$ROOT/opt/pdf-edit"
RTD="$APPDIR/runtime"
mkdir -p "$RAW" "$APPDIR"

echo "==> 解开 Ubuntu 20.04 arm64 组件"
sed 's/\r$//' "$VENDOR/debs/list.txt" | while read -r name ver file; do
    dpkg-deb -x "$VENDOR/debs/$file" "$RAW"
done

echo "==> 复制程序"
cp -r "$SRC/main.py" "$SRC/app" "$APPDIR/"
find "$APPDIR" -name "__pycache__" -prune -exec rm -rf {} +
echo "$VERSION" > "$APPDIR/VERSION"
install -m 755 "$SRC/packaging/offline/launcher.sh" "$APPDIR/pdf-edit"

echo "==> PyMuPDF、fonttools -> lib/"
python3 - "$VENDOR/wheels" "$APPDIR/lib" <<'PY'
import glob, os, shutil, sys, zipfile
src, dst = sys.argv[1], sys.argv[2]
os.makedirs(dst, exist_ok=True)
for whl in sorted(glob.glob(os.path.join(src, "*.whl"))):
    with zipfile.ZipFile(whl) as z:
        z.extractall(dst)
    print("   ", os.path.basename(whl))
for data in glob.glob(os.path.join(dst, "*.data")):
    for sub in ("purelib", "platlib"):
        d = os.path.join(data, sub)
        if os.path.isdir(d):
            for name in os.listdir(d):
                shutil.move(os.path.join(d, name), os.path.join(dst, name))
    shutil.rmtree(data)
shutil.rmtree(os.path.join(dst, "bin"), ignore_errors=True)
PY

echo "==> PyQt5 -> pyqt/"
mkdir -p "$APPDIR/pyqt/PyQt5"
DP="$RAW/usr/lib/python3/dist-packages"
cp "$DP"/sip.cpython-38-*.so "$APPDIR/pyqt/"
cp "$DP/PyQt5/__init__.py" "$APPDIR/pyqt/PyQt5/"
for m in QtCore QtGui QtWidgets QtDBus; do
    cp "$DP"/PyQt5/$m.cpython-38-*.so "$APPDIR/pyqt/PyQt5/"
done

echo "==> Python 3.8、Qt 5.12 运行环境 -> runtime/"
mkdir -p "$RTD/usr/bin" "$RTD/usr/lib/$MA" "$RTD/lib/$MA"
cp "$RAW/usr/bin/python3.8" "$RTD/usr/bin/"
cp "$RAW/usr/bin/tesseract" "$RTD/usr/bin/"
mkdir -p "$RTD/usr/share"
cp -a "$RAW/usr/share/tesseract-ocr" "$RTD/usr/share/"
for lang in chi_sim eng; do
    test -s "$RTD/usr/share/tesseract-ocr/4.00/tessdata/$lang.traineddata" || exit 1
done
cp -a "$RAW/usr/lib/python3.8" "$RTD/usr/lib/"
for d in test idlelib tkinter turtledemo lib2to3 ensurepip unittest/test distutils/tests \
         ctypes/test sqlite3/test; do
    rm -rf "$RTD/usr/lib/python3.8/$d"
done
# 指向系统目录的绝对路径链接（如 sitecustomize.py）去掉
find "$RTD/usr/lib/python3.8" -type l -lname '/*' -delete
for d in "usr/lib/$MA" "lib/$MA"; do
    if [ -d "$RAW/$d" ]; then
        find "$RAW/$d" -maxdepth 1 \( -type f -o -type l \) -name '*.so*' -exec cp -a {} "$RTD/$d/" \;
    fi
done
P="$RAW/usr/lib/$MA/qt5/plugins"
for sub in platforms/libqxcb.so platforms/libqoffscreen.so platforms/libqminimal.so \
           xcbglintegrations imageformats \
           platforminputcontexts/libcomposeplatforminputcontextplugin.so \
           platforminputcontexts/libfcitxplatforminputcontextplugin.so \
           platforminputcontexts/libibusplatforminputcontextplugin.so; do
    mkdir -p "$RTD/usr/lib/$MA/qt5/plugins/$(dirname "$sub")"
    cp -a "$P/$sub" "$RTD/usr/lib/$MA/qt5/plugins/$(dirname "$sub")/"
done
# 让自带的 Qt 只用自带的插件
cat > "$RTD/usr/bin/qt.conf" <<EOF
[Paths]
Prefix=/opt/pdf-edit/runtime/usr
Plugins=lib/$MA/qt5/plugins
EOF

echo "==> 许可证"
cp "$SRC/LICENSE" "$APPDIR/LICENSE"
mkdir -p "$APPDIR/licenses"
sed 's/\r$//' "$VENDOR/debs/list.txt" | while read -r name ver file; do
    if [ -f "$RAW/usr/share/doc/$name/copyright" ]; then
        cp "$RAW/usr/share/doc/$name/copyright" "$APPDIR/licenses/$name.copyright"
    fi
done

echo "==> 菜单项、图标、命令"
mkdir -p "$ROOT/usr/bin" "$ROOT/usr/share/applications" \
         "$ROOT/usr/share/icons/hicolor/256x256/apps" "$ROOT/usr/share/icons/hicolor/scalable/apps"
ln -s /opt/pdf-edit/pdf-edit "$ROOT/usr/bin/pdf-edit"
cp "$SRC/packaging/pdf-edit.desktop" "$ROOT/usr/share/applications/"
cp "$SRC/packaging/pdf-edit.png" "$ROOT/usr/share/icons/hicolor/256x256/apps/"
cp "$SRC/packaging/pdf-edit.svg" "$ROOT/usr/share/icons/hicolor/scalable/apps/"

echo "==> 权限"
find "$ROOT" -type d -exec chmod 755 {} +
find "$ROOT" -type f -exec chmod 644 {} +
chmod 755 "$APPDIR/pdf-edit" "$RTD/usr/bin/python3.8"

mkdir -p "$ROOT/DEBIAN"
SIZE="$(du -sk "$ROOT" | cut -f1)"
cat > "$ROOT/DEBIAN/control" <<EOF
Package: pdf-edit
Version: $VERSION
Section: office
Priority: optional
Architecture: $ARCH
Installed-Size: $SIZE
Maintainer: internal <noreply@localhost>
Description: PDF 编辑器（离线安装包）
 阅读、批注、修改文字、页面管理、签名、水印、加密。
 自带运行所需的全部组件，不需要联网。基于 PyQt5 和 PyMuPDF（AGPL）。
EOF

cat > "$ROOT/DEBIAN/postinst" <<EOF
#!/bin/sh
APP=/opt/pdf-edit
MA=$MA
if [ "\$1" = "configure" ]; then
    # 预先编译 Python 文件，加快启动
    PYTHONHOME=\$APP/runtime/usr PYTHONNOUSERSITE=1 \\
    LD_LIBRARY_PATH=\$APP/runtime/usr/lib/\$MA:\$APP/runtime/lib/\$MA \\
        \$APP/runtime/usr/bin/python3.8 -m compileall -q \$APP/runtime/usr/lib/python3.8 \\
        \$APP/lib \$APP/pyqt \$APP/app \$APP/main.py >/dev/null 2>&1 || true
    command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q /usr/share/applications || true
    command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q -f /usr/share/icons/hicolor || true
fi
exit 0
EOF

cat > "$ROOT/DEBIAN/prerm" <<'EOF'
#!/bin/sh
# 删除安装时生成的编译缓存，dpkg 不会自动删除它们
find /opt/pdf-edit -name "__pycache__" -type d -prune -exec rm -rf {} + 2>/dev/null || true
exit 0
EOF

cat > "$ROOT/DEBIAN/postrm" <<'EOF'
#!/bin/sh
if [ "$1" = "remove" ] || [ "$1" = "purge" ]; then
    rm -rf /opt/pdf-edit
fi
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q /usr/share/applications || true
exit 0
EOF
chmod 755 "$ROOT/DEBIAN/postinst" "$ROOT/DEBIAN/prerm" "$ROOT/DEBIAN/postrm"

echo "==> 打包"
mkdir -p "$OUTDIR"
DEB="$OUTDIR/pdf-edit_${VERSION}_${ARCH}.deb"
dpkg-deb --root-owner-group -Zxz --build "$ROOT" "$DEB" >/dev/null
echo "完成：$DEB（$(du -h "$DEB" | cut -f1)，安装后约 $((SIZE / 1024)) MB）"
