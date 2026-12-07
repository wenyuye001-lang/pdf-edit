#!/bin/sh
# PDF 编辑器启动脚本（离线安装包）。
#
# 按顺序尝试三种运行方式，第一次启动时选好并记住：
#   system   系统自带的 Python 和 PyQt5
#   syspy    系统的 Python 3.8 和 Qt5，加安装包自带的 PyQt5（外观和输入法与系统一致）
#   bundled  完全使用安装包自带的 Python 3.8、Qt 5.12、PyQt5
#
# 选项：--reset   重新检测运行方式
#       --python ...   用选中的运行环境执行 Python（诊断用）
#       PDF_EDIT_MODE=bundled pdf-edit   强制使用某种方式

APP=/opt/pdf-edit
RT="$APP/runtime"
VER="$(cat "$APP/VERSION" 2>/dev/null)"
case "$(uname -m)" in
    aarch64|arm64) MA=aarch64-linux-gnu ;;
    x86_64|amd64) MA=x86_64-linux-gnu ;;
    *) MA="$(uname -m)-linux-gnu" ;;
esac
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/pdf-edit"
MODEFILE="$CACHE/mode-$VER"
LOG="$CACHE/launch.log"
mkdir -p "$CACHE" 2>/dev/null || { CACHE=/tmp/pdf-edit-$(id -u); mkdir -p "$CACHE"; MODEFILE="$CACHE/mode-$VER"; LOG="$CACHE/launch.log"; }

if [ "$1" = "--reset" ]; then
    rm -f "$CACHE"/mode-*
    shift
fi

setup_mode() {
    export PYTHONNOUSERSITE=1
    case "$1" in
        system)
            PY=/usr/bin/python3
            export PYTHONPATH="$APP/lib"
            ;;
        syspy)
            PY=/usr/bin/python3
            export PYTHONPATH="$APP/lib:$APP/pyqt"
            ;;
        bundled)
            PY="$RT/usr/bin/python3.8"
            export PYTHONHOME="$RT/usr"
            export PYTHONPATH="$APP/lib:$APP/pyqt"
            export LD_LIBRARY_PATH="$RT/usr/lib/$MA:$RT/lib/$MA${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
            export QT_PLUGIN_PATH="$RT/usr/lib/$MA/qt5/plugins"
            # 系统的主题插件是给系统 Qt 编译的，不能加载到自带的 Qt 里
            unset QT_QPA_PLATFORMTHEME QT_STYLE_OVERRIDE
            ;;
        *)
            return 1
            ;;
    esac
}

check_mode() {
    (
        setup_mode "$1" || exit 1
        [ -x "$PY" ] || exit 1
        echo "== 检测 $1：$PY" >&2
        "$PY" -c "import PyQt5.QtWidgets, fitz; print('ok', fitz.VersionBind)" >&2
    ) >>"$LOG" 2>&1
}

show_error() {
    msg="PDF 编辑器无法启动。
详细信息已写入：$LOG
可以把这个文件发给技术人员。"
    if command -v zenity >/dev/null 2>&1; then
        zenity --error --title="PDF 编辑器" --text="$msg" 2>/dev/null
    elif command -v kdialog >/dev/null 2>&1; then
        kdialog --title "PDF 编辑器" --error "$msg" 2>/dev/null
    elif command -v notify-send >/dev/null 2>&1; then
        notify-send "PDF 编辑器" "$msg"
    elif command -v xmessage >/dev/null 2>&1; then
        xmessage "$msg"
    fi
    echo "$msg" >&2
}

MODE="$PDF_EDIT_MODE"
if [ -z "$MODE" ] && [ -f "$MODEFILE" ]; then
    MODE="$(cat "$MODEFILE")"
    # 记住的方式失效了（比如系统 Python 被卸载）就重新检测
    if ! ( setup_mode "$MODE" && [ -x "$PY" ] ); then
        MODE=""
        rm -f "$MODEFILE"
    fi
fi
if [ -z "$MODE" ]; then
    : > "$LOG"
    echo "PDF 编辑器 $VER，$(uname -m)，$(date)" >> "$LOG"
    for m in system syspy bundled; do
        if check_mode "$m"; then
            MODE="$m"
            echo "$m" > "$MODEFILE"
            break
        fi
    done
fi
if [ -z "$MODE" ]; then
    show_error
    exit 1
fi

setup_mode "$MODE"
export PDF_EDIT_RUN_MODE="$MODE"
if [ "$1" = "--python" ]; then
    # 诊断用：用选中的运行环境执行 Python，如 pdf-edit --python -c "import fitz"
    shift
    exec "$PY" "$@"
fi
exec "$PY" "$APP/main.py" "$@"
