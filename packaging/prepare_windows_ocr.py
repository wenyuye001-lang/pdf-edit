"""Prepare a portable x64 Tesseract runtime under build/ocr. Requires 7-Zip."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import urllib.request

BUILD = Path(__file__).resolve().parents[1] / "build"
RUNTIME = BUILD / "ocr"
MODELS = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/"
INSTALLER = ("https://github.com/tesseract-ocr/tesseract/releases/download/5.5.0/"
             "tesseract-ocr-w64-setup-5.5.0.20241111.exe")


def fetch(path, url, digest):
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
        return
    with urllib.request.urlopen(url, timeout=120) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("SHA-256 校验失败: " + url)
    path.write_bytes(data)


def main():
    seven = shutil.which("7z") or str(Path(os.environ["ProgramFiles"]) / "7-Zip/7z.exe")
    if not Path(seven).is_file():
        raise SystemExit("请先安装 7-Zip。")
    RUNTIME.mkdir(parents=True, exist_ok=True)
    installer = BUILD / "ocr.exe"
    fetch(installer, INSTALLER, "f3fc4236425b690c8be756f35793f77394ee004be0a6460a440c754d892f68bc")
    subprocess.check_call([seven, "x", str(installer), "-o" + str(RUNTIME), "-y",
                           "tesseract.exe", "*.dll", "doc/*", "tessdata/configs/*"])
    for name, digest in [
        ("chi_sim", "a5fcb6f0db1e1d6d8522f39db4e848f05984669172e584e8d76b6b3141e1f730"),
        ("eng", "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"),
    ]:
        filename = name + ".traineddata"
        fetch(RUNTIME / "tessdata" / filename, MODELS + filename, digest)
    subprocess.check_call([str(RUNTIME / "tesseract.exe"), "--tessdata-dir", "tessdata",
                           "--list-langs"], cwd=RUNTIME)


if __name__ == "__main__":
    main()
