"""สร้างตัวติดตั้ง Melodrop-Setup.exe (ตัวเล็ก: มีแค่โหมดเร็ว ไม่มี PyTorch)
วิธีใช้: cd build แล้วรัน  python build_setup.py
ต้องมีในเครื่องที่สร้าง: Inno Setup 6, node.js, อินเทอร์เน็ต (โหลด onnxruntime-directml)
ผล: E:\\DAI\\Melodrop-Setup\\Melodrop-Setup.exe
  - PyTorch / audio-separator / โมเดลอื่น ผู้ใช้โหลดเพิ่มในโปรแกรมทีหลัง (ปุ่ม "โหลดชุด AI เพิ่ม" ใช้ ai_pack.json)
"""
import importlib.metadata as md
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from packaging.requirements import Requirement

SRC = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
DIST = Path(r"E:\DAI\Melodrop-Setup")
OUT = DIST / "staging"
PYBASE = Path(sys.base_prefix)
ORT_DML = "onnxruntime-directml==1.24.4"
ROOTS = ["customtkinter", "yt-dlp", "yt-dlp-ejs", "pillow", "tkinterdnd2", "pygame", "soundfile", "numpy",
         "certifi", "flatbuffers", "protobuf", "packaging", "pip"]
ENV = {"python_version": "3.12", "sys_platform": "win32", "platform_system": "Windows", "os_name": "nt",
       "platform_machine": "AMD64", "implementation_name": "cpython", "extra": ""}


def norm(n):
    return re.sub(r"[-_.]+", "-", n).lower()


def closure(roots):
    seen, stack = {}, list(roots)
    while stack:
        n = norm(stack.pop())
        if n in seen:
            continue
        d = md.distribution(n)
        seen[n] = d
        for r in d.requires or []:
            q = Requirement(r)
            if q.marker and not q.marker.evaluate(ENV):
                continue
            stack.append(q.name)
    return seen


def copy_dist(d, site: Path):
    base = Path(d.locate_file("")).resolve()
    for rel in d.files:
        f = (base / rel).resolve()
        try:
            r = f.relative_to(base)
        except ValueError:  # เช่น ../../Scripts/xxx.exe
            continue
        if f.is_file() and "__pycache__" not in r.parts:
            (site / r).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, site / r)


if OUT.exists():
    shutil.rmtree(OUT)
py = OUT / "python"
py.mkdir(parents=True)

# ---------- 1) Python ----------
for f in PYBASE.iterdir():
    if f.is_file() and (f.suffix.lower() in (".exe", ".dll") or f.name == "LICENSE.txt"):
        shutil.copy2(f, py / f.name)
shutil.copytree(PYBASE / "DLLs", py / "DLLs")
shutil.copytree(PYBASE / "tcl", py / "tcl")
skip_lib = {"site-packages", "test", "idlelib", "ensurepip", "turtledemo", "__pycache__"}
shutil.copytree(PYBASE / "Lib", py / "Lib", ignore=lambda d, names: [n for n in names if n in skip_lib])
site = py / "Lib" / "site-packages"
site.mkdir()

# ---------- 2) ไลบรารีสำหรับโหมดเร็ว (ไม่มี PyTorch) ----------
for name, d in sorted(closure(ROOTS).items()):
    copy_dist(d, site)
with tempfile.TemporaryDirectory() as tmp:  # onnxruntime รุ่น DirectML: ใช้การ์ดจอได้ทุกยี่ห้อ
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--no-deps",
                    "--target", tmp, ORT_DML], check=True)
    for item in Path(tmp).iterdir():
        if item.name in ("bin",):
            continue
        dst = site / item.name
        if item.is_dir():
            shutil.copytree(item, dst, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy2(item, dst)
print("libs ok", flush=True)

# ---------- 3) ตัวโปรแกรม + โมเดลโหมดเร็ว ----------
app = OUT / "app"
(app / "bin").mkdir(parents=True)
(app / "models").mkdir()
for f in ("downloader.pyw", "separate.py", "mdx_onnx.py", "ai_pack.json", "app.ico"):
    shutil.copy2(SRC / f, app / f)
for f in ("LICENSE", "THIRD_PARTY_NOTICES.md"):  # สัญญาอนุญาตของโปรแกรมและของที่แถมไปด้วย
    shutil.copy2(SRC / f, OUT / f)
shutil.copy2(SRC / "bin" / "ffmpeg.exe", app / "bin" / "ffmpeg.exe")
shutil.copy2(r"C:\Program Files\nodejs\node.exe", app / "bin" / "node.exe")  # yt-dlp ใช้ถอดรหัส YouTube
for f in (SRC / "models").iterdir():  # โมเดลเร็ว + ไฟล์ตั้งค่าเล็ก ๆ ของโมเดลอื่น (ตัว .ckpt โหลดทีหลัง)
    if f.suffix in (".onnx", ".json", ".yaml"):
        shutil.copy2(f, app / "models" / f.name)

# ---------- 4) ตัวเปิดโปรแกรม ----------
subprocess.run([r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe", "-nologo", "-target:winexe",
                "-codepage:65001", f"-win32icon:{SRC / 'app.ico'}", "-r:System.Windows.Forms.dll",
                f"-out:{OUT / 'Melodrop.exe'}", str(HERE / "Launcher.cs")], check=True)
print("staging ok:", OUT, flush=True)

# ---------- 5) ตัวติดตั้ง ----------
iscc = next((p for p in (Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
                         Path.home() / r"AppData\Local\Programs\Inno Setup 6\ISCC.exe") if p.exists()), None)
if not iscc:
    raise SystemExit("ไม่พบ Inno Setup 6 (ISCC.exe)")
subprocess.run([str(iscc), "/Q", f"/DStaging={OUT}", f"/DOutDir={DIST}", f"/DIcon={SRC / 'app.ico'}",
                str(HERE / "Melodrop.iss")], check=True)
print("setup ok:", DIST / "Melodrop-Setup.exe")
