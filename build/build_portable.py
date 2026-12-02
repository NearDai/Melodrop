"""สร้างโฟลเดอร์ Melodrop แบบพกพา (มี Python + ไลบรารี + ffmpeg + node + โมเดลครบ)"""
# วิธีใช้: cd build แล้วรัน  python deps.py  ตามด้วย  python build_portable.py
# ผลอยู่ที่ E:\DAI\Melodrop-Portable\Melodrop (เครื่องที่สร้างต้องมี node.js และ 7-Zip ถ้าจะ zip)
import hashlib
import importlib.metadata as md
import json
import os
import shutil
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent  # โฟลเดอร์โปรแกรม (build อยู่ข้างใน)
OUT = Path(r"E:\DAI\Melodrop-Portable\Melodrop")
PYBASE = Path(sys.base_prefix)
HERE = Path(__file__).resolve().parent
SKIP_DISTS = {"imageio-ffmpeg"}  # ffmpeg อยู่ใน app/bin แล้ว

if OUT.exists():
    shutil.rmtree(OUT)
(OUT / "app" / "bin").mkdir(parents=True)
(OUT / "app" / "models").mkdir()
py = OUT / "python"

# ---------- 1) Python ----------
py.mkdir()
for f in PYBASE.iterdir():
    if f.is_file() and (f.suffix.lower() in (".exe", ".dll") or f.name == "LICENSE.txt"):
        shutil.copy2(f, py / f.name)
shutil.copytree(PYBASE / "DLLs", py / "DLLs")
shutil.copytree(PYBASE / "tcl", py / "tcl")
skip_lib = {"site-packages", "test", "idlelib", "ensurepip", "turtledemo", "__pycache__"}
shutil.copytree(PYBASE / "Lib", py / "Lib", ignore=lambda d, names: [n for n in names if n in skip_lib])
site = py / "Lib" / "site-packages"
site.mkdir()
print("python ok", flush=True)

# ---------- 2) ไลบรารีที่โปรแกรมใช้ (ตาม deps.json) ----------
names = json.load(open(HERE / "deps.json"))
copied = 0
for n in names:
    if n in SKIP_DISTS:
        continue
    d = md.distribution(n)
    base = Path(d.locate_file(""))
    files = d.files
    if not files:
        raise SystemExit(f"no RECORD for {n}")
    for rel in files:
        srcf = (base / rel).resolve()
        try:
            relp = srcf.relative_to(base.resolve())
        except ValueError:  # เช่น ../../Scripts/xxx.exe ไม่ต้องเอา
            continue
        if not srcf.is_file() or "__pycache__" in relp.parts:
            continue
        dst = site / relp
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(srcf, dst)
        copied += 1
print("site-packages files", copied, flush=True)

# ---------- 3) ตัวโปรแกรม ----------
for f in ("downloader.pyw", "separate.py"):
    shutil.copy2(SRC / f, OUT / "app" / f)
shutil.copy2(SRC / "bin" / "ffmpeg.exe", OUT / "app" / "bin" / "ffmpeg.exe")
shutil.copy2(r"C:\Program Files\nodejs\node.exe", OUT / "app" / "bin" / "node.exe")  # yt-dlp ใช้ถอดรหัส YouTube

# ---------- 4) โมเดล: Roformer แปลงเป็น 16 บิต ----------
import torch  # noqa: E402

fp16 = {}
for f in sorted((SRC / "models").iterdir()):
    dst = OUT / "app" / "models" / f.name
    if f.suffix == ".ckpt":
        sd = torch.load(f, map_location="cpu", weights_only=True)
        torch.save({k: (v.half() if v.is_floating_point() else v) for k, v in sd.items()}, dst)
        h = hashlib.sha256()
        with open(dst, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 22), b""):
                h.update(chunk)
        fp16[f.name] = h.hexdigest()
        print(f"{f.name}: {f.stat().st_size >> 20} MB -> {dst.stat().st_size >> 20} MB", flush=True)
        del sd
    elif f.is_file() and not f.name.endswith((".partial", ".download")):
        shutil.copy2(f, dst)
json.dump(fp16, open(OUT / "app" / "models" / "fp16.json", "w"), indent=1)
print("models ok", flush=True)

# ---------- 5) ตัดไฟล์สำหรับนักพัฒนาของ PyTorch ----------
torch_dir = site / "torch"
shutil.rmtree(torch_dir / "include", ignore_errors=True)
shutil.rmtree(torch_dir / "share", ignore_errors=True)
for f in (torch_dir / "lib").glob("*.lib"):
    f.unlink()

# ---------- 6) pip (ไว้อัปเดต yt-dlp) ----------
d = md.distribution("pip")
base = Path(d.locate_file("")).resolve()
for rel in d.files:
    f = (base / rel).resolve()
    try:
        r = f.relative_to(base)
    except ValueError:
        continue
    if f.is_file() and "__pycache__" not in r.parts:
        (site / r).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, site / r)

# ---------- 7) ตัวเปิดโปรแกรม ไอคอน และไฟล์สำหรับผู้ใช้ ----------
import subprocess  # noqa: E402

shutil.copy2(SRC / "app.ico", OUT / "app" / "app.ico")
subprocess.run([r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe", "-nologo", "-target:winexe",
                "-codepage:65001", f"-win32icon:{SRC / 'app.ico'}", "-r:System.Windows.Forms.dll",
                f"-out:{OUT / 'Melodrop.exe'}", str(HERE / "Launcher.cs")], check=True)
for f in ("อัปเดต yt-dlp.bat", "อ่านก่อนใช้.txt"):
    shutil.copy2(HERE / f, OUT / f)
print("done:", OUT)
