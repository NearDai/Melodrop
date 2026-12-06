"""สร้างโฟลเดอร์ Melodrop ของโค้ดรุ่นที่กำลังทำอยู่ ไว้ทดสอบ (เปิดด้วย Melodrop.exe ในโฟลเดอร์นั้น)
วิธีใช้: cd build แล้วรัน  python build_test.py [โฟลเดอร์ปลายทาง]     (ไม่ระบุ = Melodrop-test ข้างโฟลเดอร์โค้ด)

โฟลเดอร์ที่ได้ครบในตัว แยกขาดจาก Melodrop ที่ติดตั้งไว้ในเครื่อง (การตั้งค่า โมเดล ส่วนเสริม เป็นของตัวเอง):
  - โค้ดโปรแกรม: จากโฟลเดอร์นี้ (รุ่นที่กำลังแก้)
  - ชุดเครื่องมือ (Python + ไลบรารี + ffmpeg + node + โมเดล): คัดลอกครั้งเดียวจาก Melodrop ที่ติดตั้งไว้ (ราว 5 GB)
    ครั้งถัดไปคัดลอกเฉพาะไฟล์ที่เปลี่ยน แก้โค้ดแล้วรันซ้ำจึงใช้เวลาไม่กี่วินาที
ไม่ต้องมี Inno Setup (ไม่ได้สร้างตัวติดตั้ง ถ้าจะแจกให้คนอื่นใช้ build_setup.py)
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
OUT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else SRC.parent / "Melodrop-test"
RUNTIME = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Melodrop"  # ที่มาของชุดเครื่องมือ
CODE = ("downloader.pyw", "separate.py", "mdx_onnx.py", "rof_onnx.py", "ai_pack.json", "app.ico")

if not (RUNTIME / "python" / "pythonw.exe").exists():
    raise SystemExit(f"ไม่พบชุดเครื่องมือที่ {RUNTIME} (ต้องมี Melodrop ติดตั้งไว้ในเครื่องเพื่อคัดลอก Python/ไลบรารี/โมเดล)")
if OUT == RUNTIME or RUNTIME in OUT.parents:
    raise SystemExit("ปลายทางต้องไม่ใช่โฟลเดอร์ของ Melodrop ที่ติดตั้งไว้")


def mirror(src: Path, dst: Path):
    """คัดลอกทั้งโฟลเดอร์ (เฉพาะไฟล์ใหม่/ที่เปลี่ยน)  ไม่ลบไฟล์ที่ปลายทางมีเพิ่ม เช่น โมเดลที่โหลดเพิ่มในรุ่นทดสอบ"""
    r = subprocess.run(["robocopy", str(src), str(dst), "/E", "/MT:16", "/XD", "__pycache__",
                        "/NFL", "/NDL", "/NJH", "/NJS", "/NP"])
    if r.returncode >= 8:  # robocopy: ต่ำกว่า 8 = สำเร็จ
        raise SystemExit(f"คัดลอก {src} ไม่สำเร็จ (robocopy {r.returncode})")


# ---------- 1) ชุดเครื่องมือ ----------
print("คัดลอก Python + ไลบรารี ... (ครั้งแรกหลายนาที)", flush=True)
mirror(RUNTIME / "python", OUT / "python")
print("คัดลอกโมเดล + ffmpeg ...", flush=True)
mirror(RUNTIME / "app" / "models", OUT / "app" / "models")
mirror(RUNTIME / "app" / "bin", OUT / "app" / "bin")
if (RUNTIME / "app" / "npu").exists():
    mirror(RUNTIME / "app" / "npu", OUT / "app" / "npu")
for f in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
    shutil.copy2(SRC / f, OUT / f)
cfg = RUNTIME / "app" / "config.json"  # ครั้งแรก: เริ่มด้วยการตั้งค่าเดิมของผู้ใช้ (หลังจากนั้นรุ่นทดสอบเก็บของตัวเอง)
if cfg.exists() and not (OUT / "app" / "config.json").exists():
    shutil.copy2(cfg, OUT / "app" / "config.json")

# ---------- 2) โค้ดรุ่นที่กำลังทำ ----------
for f in CODE:
    shutil.copy2(SRC / f, OUT / "app" / f)
print("โค้ด ok", flush=True)

# ---------- 3) ตัวเปิดโปรแกรม ----------
subprocess.run([r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe", "-nologo", "-target:winexe",
                "-codepage:65001", f"-win32icon:{SRC / 'app.ico'}", "-r:System.Windows.Forms.dll",
                f"-out:{OUT / 'Melodrop.exe'}", str(HERE / "Launcher.cs")], check=True)
print("เสร็จแล้ว เปิดด้วย:", OUT / "Melodrop.exe")
