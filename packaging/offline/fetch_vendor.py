"""下载离线安装包需要的全部组件（在能上网的电脑上执行，Windows 也可以）。

    python packaging/offline/fetch_vendor.py

下载到 packaging/offline/vendor/：
  debs/    Ubuntu 20.04（focal）arm64 的 Python 3.8、Qt 5.12、PyQt5、中文输入法插件。
           银河麒麟 V10 SP1 基于 Ubuntu 20.04，系统库版本一致。
  wheels/  PyMuPDF、fonttools 的 aarch64 安装包（Python 3.8）。
然后在 Linux 上执行 build_offline_deb.sh 打包。
"""
import lzma
import os
import re
import subprocess
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
VENDOR = os.path.join(HERE, "vendor")
MIRROR = "http://ports.ubuntu.com/ubuntu-ports/"
SUITES = ["focal", "focal-updates"]
COMPONENTS = ["main", "universe"]

# 要放进安装包的软件包（依赖会自动带上）
ROOTS = ["tesseract-ocr", "tesseract-ocr-chi-sim", "tesseract-ocr-eng",
         "python3.8", "libpython3.8-stdlib", "python3-pyqt5", "python3-sip", "libqt5widgets5",
         "libqt5gui5", "libqt5dbus5", "fcitx-frontend-qt5",
         "libmpdec2", "libffi7", "libssl1.1", "libsqlite3-0"]

# 不放进安装包的：系统基础库、显卡驱动、X11、字体等，用麒麟系统自带的
EXCLUDE = set("""
libc6 libgcc-s1 libstdc++6 libx11-6 libx11-data libxcb1 libxau6 libxdmcp6 libxext6 libxrender1
libgl1 libglx0 libglvnd0 libegl1 libgles2 libglx-mesa0 libgl1-mesa-dri libegl-mesa0 libgbm1
libdrm2 libdrm-common libdrm-amdgpu1 libdrm-nouveau2 libdrm-radeon1 libwayland-client0
libwayland-server0 libwayland-egl1 libwayland-cursor0 libfontconfig1 fontconfig fontconfig-config
fonts-dejavu-core ttf-bitstream-vera fonts-liberation libfreetype6 libglib2.0-0 libdbus-1-3 dbus
libsystemd0 libudev1 libselinux1 libpcre3 libpcre2-8-0 libmount1 libblkid1 libuuid1 liblzma5
libzstd1 liblz4-1 libgcrypt20 libgpg-error0 zlib1g libbz2-1.0 libexpat1 tzdata debconf perl-base
dpkg libqt5designer5 libqt5help5 libqt5test5 libqt5xml5 libqt5network5 libqt5printsupport5
libqt5sql5 libqt5sql5-sqlite qt5-gtk-platformtheme qttranslations5-l10n libgtk-3-0
shared-mime-info mime-support readline-common libreadline8 libncursesw6 libtinfo6 libdb5.3
libgdbm6 libgdbm-compat4 python3 python3-minimal lsb-base adduser passwd libcap2 libcrypt1
libnsl2 libtirpc3 libtirpc-common libgssapi-krb5-2 libkrb5-3 libk5crypto3 libkrb5support0
libcom-err2 libkeyutils1 libvulkan1 libxshmfence1 libxxf86vm1 libxfixes3 libxdamage1 libsensors5
libllvm12 libllvm11 libelf1 libedit2 libbsd0 libpciaccess0
""".split())

WHEELS = ["PyMuPDF==1.24.11", "fonttools==4.57.0"]


def vkey(v):
    """Debian 版本号的比较键（够用来在 focal 和 focal-updates 之间挑新版本）。"""
    epoch = 0
    if ":" in v:
        e, v = v.split(":", 1)
        epoch = int(e)
    key = []
    for p in re.findall(r"\d+|[a-zA-Z]+|~|[^\da-zA-Z~]", v):
        if p.isdigit():
            key.append((2, int(p), ""))
        elif p == "~":
            key.append((0, 0, ""))
        else:
            key.append((1, 0, p))
    return (epoch, key)


def load(indexes):
    pkgs, provides = {}, {}
    for path in indexes:
        data = lzma.open(path).read().decode("utf-8", "replace")
        for block in data.split("\n\n"):
            f = {}
            last = None
            for line in block.splitlines():
                if line.startswith(" ") and last:
                    f[last] += "\n" + line
                    continue
                if ":" in line:
                    k, v = line.split(":", 1)
                    f[k] = v.strip()
                    last = k
            if "Package" not in f:
                continue
            name = f["Package"]
            old = pkgs.get(name)
            if old is None or vkey(f["Version"]) > vkey(old["Version"]):
                pkgs[name] = f
            for pv in f.get("Provides", "").split(","):
                pv = pv.strip().split(" ")[0]
                if pv:
                    provides.setdefault(pv, set()).add(name)
    return pkgs, provides


def deps_of(f):
    out = []
    for field in ("Pre-Depends", "Depends"):
        for group in f.get(field, "").split(","):
            group = group.strip()
            if not group:
                continue
            alts = [re.sub(r"\(.*?\)|\[.*?\]|<.*?>", "", a).strip().split(":")[0] for a in group.split("|")]
            out.append([a for a in alts if a])
    return out


def resolve(pkgs, provides, roots, exclude):
    chosen, order = set(), []
    stack = list(roots)
    while stack:
        name = stack.pop()
        if name in chosen or name in exclude:
            continue
        if name not in pkgs:
            cands = sorted(provides.get(name, []))
            if not cands:
                print("  缺少：", name)
                continue
            name = cands[0]
            if name in chosen or name in exclude:
                continue
        chosen.add(name)
        order.append(name)
        for alts in deps_of(pkgs[name]):
            if any(a in chosen or a in exclude for a in alts):
                continue
            pick = next((a for a in alts if a in pkgs), None)
            if pick is None:
                pick = next((sorted(provides[a])[0] for a in alts if a in provides), None)
            if pick is None:
                print("  无法满足：", alts, "（", name, "）")
                continue
            stack.append(pick)
    return order


def fetch_debs():
    idx_dir = os.path.join(VENDOR, "index")
    deb_dir = os.path.join(VENDOR, "debs")
    os.makedirs(idx_dir, exist_ok=True)
    os.makedirs(deb_dir, exist_ok=True)
    indexes = []
    for suite in SUITES:
        for comp in COMPONENTS:
            path = os.path.join(idx_dir, "%s_%s_arm64.xz" % (suite, comp))
            if not os.path.exists(path):
                print("下载索引", suite, comp)
                urllib.request.urlretrieve("%sdists/%s/%s/binary-arm64/Packages.xz" % (MIRROR, suite, comp), path)
            indexes.append(path)
    pkgs, provides = load(indexes)
    order = resolve(pkgs, provides, ROOTS, EXCLUDE)
    keep = set()
    total = 0
    with open(os.path.join(deb_dir, "list.txt"), "w", newline="\n") as lst:
        for name in sorted(order):
            f = pkgs[name]
            local = os.path.join(deb_dir, os.path.basename(f["Filename"]))
            keep.add(os.path.basename(local))
            if not os.path.exists(local) or os.path.getsize(local) != int(f["Size"]):
                print("下载", os.path.basename(local))
                urllib.request.urlretrieve(MIRROR + f["Filename"], local + ".part")
                os.replace(local + ".part", local)
            total += int(f["Size"])
            lst.write("%s %s %s\n" % (name, f["Version"], os.path.basename(local)))
    for fn in os.listdir(deb_dir):  # 清掉旧版本
        if fn.endswith(".deb") and fn not in keep:
            os.remove(os.path.join(deb_dir, fn))
    print("deb：%d 个包，%.1f MB" % (len(order), total / 1e6))


def fetch_wheels():
    whl_dir = os.path.join(VENDOR, "wheels")
    os.makedirs(whl_dir, exist_ok=True)
    cmd = [sys.executable, "-m", "pip", "download", "--no-deps", "--only-binary=:all:",
           "--python-version", "3.8", "--implementation", "cp",
           "--platform", "manylinux2014_aarch64", "--platform", "manylinux_2_17_aarch64",
           "-d", whl_dir] + WHEELS
    subprocess.check_call(cmd)


if __name__ == "__main__":
    fetch_debs()
    fetch_wheels()
    print("完成：", VENDOR)
