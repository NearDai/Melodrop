"""สร้างตัวติดตั้ง Melodrop-Setup.exe (ตัวเล็ก: มีแค่โหมดเร็ว ไม่มี PyTorch)
วิธีใช้: cd build แล้วรัน  python build_setup.py
ต้องมีในเครื่องที่สร้าง: Inno Setup 6, node.js, อินเทอร์เน็ต (โหลด onnxruntime-directml)
ผล (ใน E:\\DAI\\Melodrop-Setup แนบทั้ง 3 ไฟล์ใน GitHub Release tag vX.Y):
  - Melodrop-Setup.exe  ตัวติดตั้งเต็ม (คนลงใหม่ / เครื่องที่ชุดเครื่องมือเก่ากว่า)
  - Melodrop-update.zip เฉพาะโค้ดโปรแกรม (ราว 100 KB) ปุ่มอัปเดตใช้เมื่อชุดเครื่องมือเหมือนเดิม
  - update.json         บอกรุ่น + รหัสชุดเครื่องมือ (Python/ไลบรารี/ffmpeg/โมเดล) ให้ปุ่มอัปเดตเลือกว่าต้องโหลดอะไร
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
for f in ("downloader.pyw", "separate.py", "mdx_onnx.py", "rof_onnx.py", "ai_pack.json", "app.ico"):
    shutil.copy2(SRC / f, app / f)
for f in ("LICENSE", "THIRD_PARTY_NOTICES.md"):  # สัญญาอนุญาตของโปรแกรมและของที่แถมไปด้วย
    shutil.copy2(SRC / f, OUT / f)
shutil.copy2(SRC / "bin" / "ffmpeg.exe", app / "bin" / "ffmpeg.exe")
shutil.copy2(r"C:\Program Files\nodejs\node.exe", app / "bin" / "node.exe")  # yt-dlp ใช้ถอดรหัส YouTube
for f in (SRC / "models").iterdir():  # โมเดลเร็ว + ไฟล์ตั้งค่าเล็ก ๆ ของโมเดลอื่น (ตัว .ckpt โหลดทีหลัง)
    # .onnx: เฉพาะโมเดลเร็ว (RoFormer ที่แปลงเป็น ONNX ในเครื่องนี้ไม่ใส่ แต่ละเครื่องแปลงเอง)
    if f.name == "UVR-MDX-NET-Inst_HQ_3.onnx" or (f.suffix in (".json", ".yaml") and not f.name.endswith(".onnx.json")):
        shutil.copy2(f, app / "models" / f.name)

# ---------- 3.5) ส่วนประกอบ: โค้ด (อัปเดตได้ทีละนิด) / ชุดเครื่องมือ (ที่เหลือทั้งหมด) ----------
import hashlib
import json
import zipfile

APP_VERSION = re.search(r'^APP_VERSION = "([^"]+)"', (SRC / "downloader.pyw").read_text(encoding="utf-8"), re.M)[1]
CODE = ["app/downloader.pyw", "app/separate.py", "app/mdx_onnx.py", "app/rof_onnx.py", "app/ai_pack.json", "app/app.ico",
        "LICENSE", "THIRD_PARTY_NOTICES.md"]


def runtime_id() -> str:
    """รหัสของชุดเครื่องมือ: เปลี่ยนเมื่อ Python/ไลบรารี/ffmpeg/node/โมเดลที่แถมมาเปลี่ยน
    (ไม่นับโค้ดโปรแกรม และไม่นับ yt-dlp ซึ่งอัปเดตแยกในโปรแกรมอยู่แล้ว)"""
    h = hashlib.sha256()
    h.update((HERE / "Launcher.cs").read_bytes())  # ตัวเปิดโปรแกรม: คอมไพล์ใหม่ทุกครั้งไฟล์ไม่เหมือนเดิม ใช้ซอร์สแทน
    for p in sorted(OUT.rglob("*")):
        rel = p.relative_to(OUT).as_posix()
        if not p.is_file() or rel in CODE or rel in ("runtime.json", "Melodrop.exe") or "__pycache__" in rel:
            continue
        if ".dist-info/" in rel and p.name in ("RECORD", "INSTALLER", "direct_url.json"):
            continue  # pip เขียนใหม่ทุกครั้งที่ติดตั้ง (ที่อยู่ชั่วคราว) แม้ไลบรารีเหมือนเดิม
        parts = rel.split("/")
        if "site-packages" in parts:
            top = (parts[parts.index("site-packages") + 1:] or [""])[0].lower()
            if re.match(r"yt_dlp(_ejs)?($|-)", top):
                continue
        h.update(rel.encode())
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


RUNTIME = runtime_id()
(OUT / "runtime.json").write_text(json.dumps({"runtime": RUNTIME, "version": APP_VERSION}), encoding="utf-8")
zpath = DIST / "Melodrop-update.zip"
with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for rel in CODE:
        z.write(OUT / rel, rel)
zbytes = zpath.read_bytes()
print("runtime:", RUNTIME, "| update.zip:", len(zbytes), "bytes", flush=True)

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
(DIST / "update.json").write_text(json.dumps({
    "version": APP_VERSION, "runtime": RUNTIME,
    "update": {"asset": zpath.name, "size": len(zbytes), "sha256": hashlib.sha256(zbytes).hexdigest()},
    "setup": {"asset": "Melodrop-Setup.exe", "size": (DIST / "Melodrop-Setup.exe").stat().st_size},
}, indent=1), encoding="utf-8")
print("แนบใน Release tag v" + APP_VERSION + ": Melodrop-Setup.exe, Melodrop-update.zip, update.json")
