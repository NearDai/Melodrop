"""Melodrop: วางลิงก์ > ยืนยัน > เลือกแบบไฟล์จากรายการ > ดาวน์โหลด

ข้างในใช้ yt-dlp (ดาวน์โหลด) + ffmpeg (รวมไฟล์/แปลง MP3) + CustomTkinter (หน้าตา)
"""
import io
import json
import os
import queue
import re
import ctypes
import importlib.metadata as md
import shutil
import site
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import urllib.request
from pathlib import Path
from importlib.util import find_spec
from tkinter import filedialog, messagebox



class Later:
    """เรียก fn ในเธรดเบื้องหลังทันที (ระหว่างที่โปรแกรมยังโหลดส่วนอื่นอยู่)  get() = รอผล"""

    def __init__(self, fn):
        self.out = None
        self.th = threading.Thread(target=lambda: setattr(self, "out", fn()), daemon=True)
        self.th.start()

    def get(self):
        self.th.join()
        return self.out


class LazyModule:
    """โมดูลที่โหลดนาน (yt-dlp ราว 0.3 วินาที): โหลดในเธรดเบื้องหลังตั้งแต่เปิดโปรแกรม หน้าต่างขึ้นได้เลยไม่ต้องรอ
    ใช้เหมือนโมดูลปกติ (ถ้ายังโหลดไม่เสร็จจะรอตรงที่ใช้ครั้งแรก)"""

    def __init__(self, name: str):
        self._name = name
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self):
        import importlib

        return importlib.import_module(self._name)

    def __getattr__(self, attr):
        return getattr(self._load(), attr)


def find_gpu() -> str:
    """ชื่อการ์ดจอที่ DirectML ใช้ได้ (ทุกยี่ห้อ) ไม่มีคืนข้อความว่าง"""
    if os.name != "nt":
        return ""
    try:
        r = subprocess.run(["pnputil", "/enum-devices", "/class", "Display"], capture_output=True, timeout=5,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        out = r.stdout.decode("utf-8", "replace") + r.stdout.decode("mbcs", "replace")
        for line in out.splitlines():
            val = line.split(":", 1)[-1].strip()
            if re.search(r"NVIDIA|AMD|Radeon|Intel|Arc|Qualcomm|Adreno", val) and "Basic" not in val:
                return val
    except Exception:
        pass
    return ""


def find_npu() -> str:
    """ชื่อ NPU ของ Intel ในเครื่อง (เช่น "Intel(R) AI Boost") ไม่มีคืนข้อความว่าง"""
    if os.name != "nt":
        return ""
    try:
        r = subprocess.run(["pnputil", "/enum-devices", "/class", "ComputeAccelerator"], capture_output=True,
                           timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
        out = r.stdout.decode("utf-8", "replace") + r.stdout.decode("mbcs", "replace")
        m = re.search(r"(Intel\(R\) AI Boost|Intel[^\r\n]*NPU[^\r\n]*)", out)
        return m[1].strip() if m else ""
    except Exception:
        return ""


# ถามเครื่องว่ามีการ์ดจอ/NPU อะไร (เรียกโปรแกรมของ Windows ราว 0.1 วินาที): เริ่มถามเลย เดินไปพร้อมกับการโหลดไลบรารีด้านล่าง
GPU_NAME, NPU_NAME = Later(find_gpu), Later(find_npu)

try:
    import customtkinter as ctk
    from PIL import Image

    if not find_spec("yt_dlp"):
        raise ImportError(name="yt_dlp")
    yt_dlp = LazyModule("yt_dlp")
except ImportError as e:
    from tkinter import messagebox

    tk.Tk().withdraw()
    messagebox.showerror("ติดตั้งไม่ครบ", f"ขาด {e.name}\nให้ดับเบิลคลิก setup.bat ก่อน")
    sys.exit(1)

try:  # ลากไฟล์มาวางในหน้าต่าง (ไม่มีก็ใช้โปรแกรมได้ปกติ แค่ลากวางไม่ได้)
    from tkinterdnd2 import DND_FILES, DND_TEXT, TkinterDnD

    DND_BASES = (TkinterDnD.DnDWrapper,)
except Exception:
    TkinterDnD = None
    DND_BASES = ()

APP_DIR = Path(__file__).resolve().parent
MEDIA_EXT = {".mp3", ".m4a", ".wav", ".flac", ".ogg", ".opus", ".webm", ".aac", ".wma", ".aiff", ".aif",
             ".mp4", ".mkv", ".mov", ".avi", ".wmv", ".flv", ".m4v", ".3gp", ".ts"}
BIN_DIR = APP_DIR / "bin"
CONFIG = APP_DIR / "config.json"
APP_VERSION = "1.2.1"
RELEASES_API = "https://api.github.com/repos/NearDai/Melodrop/releases/latest"
RELEASES_PAGE = "https://github.com/NearDai/Melodrop/releases/latest"
ICON_FILE = APP_DIR / "app.ico"
DEFAULT_FOLDER = Path.home() / "Downloads" / "Melodrop"

# ---------- ธีม ----------
# แต่ละธีมกำหนดสี มุมโค้ง (RADIUS) การวางหัว (HEADER: left/center) และรูปแบบรายการ (TILES: การ์ด 2 คอลัมน์)
THEMES = {
    # ค่าเริ่มต้น: ม่วงลาเวนเดอร์  (MUSIC = สีของเสียงดนตรีในหน้าแยกเสียง)
    "lavender": dict(
        NAME="Lavender", LIGHT=True, BG="#f7f3ff", CARD="#ffffff", CARD_SEL="#efe8ff", LINE="#e7defa",
        LINE2="#d8cbf3", ACCENT="#8f6ee8", ACCENT_HOVER="#7c5adb", ON_ACCENT="#ffffff", TEXT="#2e2645",
        MUTED="#857ba0", GOOD="#2f9e6a", BAD="#e5484d", RAIL="#efe8fc", MUSIC="#3fb59c",
    ),
    # มืด น้ำเงินทะเลลึก
    "ocean": dict(
        NAME="Midnight Ocean", LIGHT=False, BG="#0f1720", CARD="#16212c", CARD_SEL="#163246", LINE="#22303e",
        LINE2="#2c3d4e", ACCENT="#3fb6ff", ACCENT_HOVER="#2aa3ee", ON_ACCENT="#06121c", TEXT="#e8f1f8",
        MUTED="#8aa0b3", GOOD="#3ddc97", BAD="#ff6b6b", RAIL="#0c131b", MUSIC="#f2b84b",
    ),
    # พาสเทลอื่น ๆ
    "peach": dict(
        NAME="Peach", LIGHT=True, BG="#fff6f0", CARD="#ffffff", CARD_SEL="#ffece4", LINE="#f4dfd4",
        LINE2="#ecccbd", ACCENT="#ff7a59", ACCENT_HOVER="#f2603d", ON_ACCENT="#ffffff", TEXT="#3a2823",
        MUTED="#9b7f74", GOOD="#2f9e6a", BAD="#e5484d", RAIL="#fbe9df", MUSIC="#2c9c88",
    ),
    "sakura": dict(
        NAME="Sakura", LIGHT=True, BG="#fff3f6", CARD="#ffffff", CARD_SEL="#ffe6ed", LINE="#f8dce4",
        LINE2="#f0c6d2", ACCENT="#ec6f93", ACCENT_HOVER="#de5a80", ON_ACCENT="#ffffff", TEXT="#3b2430",
        MUTED="#a07d8b", GOOD="#2f9e6a", BAD="#e5484d", RAIL="#fde8ee", MUSIC="#4f97de",
    ),
    "sky": dict(
        NAME="Sky", LIGHT=True, BG="#f0f7ff", CARD="#ffffff", CARD_SEL="#e2efff", LINE="#d9e7f7",
        LINE2="#c4d8ef", ACCENT="#4a95e6", ACCENT_HOVER="#3683d6", ON_ACCENT="#ffffff", TEXT="#1d2a3a",
        MUTED="#71849a", GOOD="#2f9e6a", BAD="#e5484d", RAIL="#e4effc", MUSIC="#f08c5a",
    ),
    "mint": dict(
        NAME="Mint", LIGHT=True, BG="#effaf5", CARD="#ffffff", CARD_SEL="#def5ea", LINE="#d3ede1",
        LINE2="#bde3d1", ACCENT="#25a77a", ACCENT_HOVER="#1d9469", ON_ACCENT="#ffffff", TEXT="#173229",
        MUTED="#6c8f82", GOOD="#1d9469", BAD="#e5484d", RAIL="#e2f4eb", MUSIC="#ec7f9c",
    ),
    "lemon": dict(
        NAME="Lemon", LIGHT=True, BG="#fffbea", CARD="#ffffff", CARD_SEL="#fff3c4", LINE="#f5ebc4",
        LINE2="#eadca3", ACCENT="#e8a90c", ACCENT_HOVER="#d49a06", ON_ACCENT="#3a2c05", TEXT="#3a3220",
        MUTED="#94885f", GOOD="#2f9e6a", BAD="#e5484d", RAIL="#fbf3d2", MUSIC="#7a8ce0",
    ),
    "sage": dict(
        NAME="Sage", LIGHT=True, BG="#f3f6ef", CARD="#ffffff", CARD_SEL="#e6eedd", LINE="#dfe6d6",
        LINE2="#cbd6be", ACCENT="#6f9a52", ACCENT_HOVER="#5f8845", ON_ACCENT="#ffffff", TEXT="#263021",
        MUTED="#76826c", GOOD="#4f8a3a", BAD="#e5484d", RAIL="#e8eee1", MUSIC="#d9826a",
    ),
}
for _t in THEMES.values():  # ค่าที่ทุกธีมใช้เหมือนกัน
    _t.update(RADIUS=16, HEADER="center", TILES=True, ICON="●")
FONT = "Leelawadee UI"

# ---------- ภาษา ----------
# ข้อความในโปรแกรมเขียนเป็นภาษาไทย แล้วครอบด้วย T(...)  ถ้าเลือกภาษาอังกฤษ จะดึงคำแปลจาก EN
# ข้อความที่มีค่าแทรก ใช้ {ชื่อ} แล้วส่งค่าเข้ามา เช่น T("เตรียมไฟล์ {name}…", name=...)
LANG = "th"
LANGS = {"th": "ไทย", "en": "English"}


def T(text: str, **kw) -> str:
    if LANG == "en":
        text = EN.get(text, text)
    return text.format(**kw) if kw else text


EN = {
    # หน้าหลัก
    "ดาวน์โหลด": "Download",
    "แยกเสียง": "Separate",
    "ไฟล์ของฉัน": "My files",
    "ตั้งค่า": "Settings",
    "ลิงก์ YouTube": "YouTube link",
    "ยืนยัน": "Go",
    "กำลังอ่าน…": "Reading…",
    "หยุด": "Stop",
    "บันทึกที่": "Save to",
    "เปลี่ยน": "Change",
    "เปิด": "Open",
    "ปิด": "Close",
    "พร้อม": "Ready",
    "วางลิงก์ YouTube ในช่องด้านบน": "Paste a YouTube link above",
    "ได้ทั้งคลิปเดี่ยวและเพลย์ลิสต์": "Single videos and playlists",
    "จากไฟล์ในเครื่อง": "From a file on this computer",
    "เลือกไฟล์…": "Choose file…",
    "ช่วงเวลา": "Time range",
    "ตัดเฉพาะช่วงเวลา": "Trim to a range",
    "เลือกจากบทในคลิป…": "Pick a chapter…",
    "ได้ไฟล์ยาว {a}  (จากทั้งหมด {b})": "Output length {a}  (of {b})",
    "เริ่ม": "Start",
    "ถึง": "to",
    "▶ ดูช่วงนี้ใน YouTube": "▶ Preview on YouTube",
    "พิมพ์เวลาแบบ 01:30.250 (นาที:วินาที.มิลลิวินาที) แล้วกด Enter  ·  ลูกศรขึ้น/ลง ขยับ 0.1 วิ "
    "(Shift = 1 วิ, Ctrl = 0.01 วิ)":
        "Type a time like 01:30.250 (min:sec.ms) and press Enter  ·  Up/Down arrows move 0.1 s "
        "(Shift = 1 s, Ctrl = 0.01 s)",
    "อ่านเวลาไม่ออก พิมพ์แบบ 1:30 หรือ 1:02:30": "Can't read that time. Type it like 1:30 or 1:02:30",
    "แบบไฟล์": "Format",
    "วิดีโอ MP4": "Video MP4",
    "วิดีโอ": "Video",
    "แยกเสียงร้อง": "Separate vocals",
    "โมเดล AI ที่ใช้แยก": "AI model",
    "ประมวลผลด้วย": "Run on",
    "การ์ดจอ (GPU)": "Graphics card (GPU)",
    "การ์ดจอ (ไม่พบ)": "GPU (not found)",
    "แยกเสียงด้วยการ์ดจอ (เร็ว)": "Separating on the graphics card (fast)",
    "แยกเสียงด้วย CPU: ช้ากว่าการ์ดจอหลายเท่า":
        "Separating on the CPU: several times slower",
    "ไม่มีตัวเลือกในหมวดนี้": "No options in this category",
    "เพิ่มไฟล์…": "Add files…",
    "เลือกไฟล์แล้ว กดแยกเสียงได้เลย": "File chosen. Press Separate",
    # คิวแยกเสียงหลายไฟล์
    "{n} ไฟล์ในคิว": "{n} files in the queue",
    "เลือกไว้ {n} ไฟล์ กดแยกเสียงเพื่อแยกต่อคิว แล้วบันทึกผลให้เลย":
        "{n} files chosen. Press Separate to process them one after another and save the results",
    "แยกเสียง {n} ไฟล์": "Separate {n} files",
    "บันทึกเป็น": "Save as",
    "ที่ {path}": "in {path}",
    "กำลังแยก…": "Separating…",
    "✔ เสร็จ": "✔ Done",
    "✘ ไม่สำเร็จ": "✘ Failed",
    "ไฟล์ {i}/{n} · ": "File {i}/{n} · ",
    "แยกเสียงเสร็จ {k} จาก {n} ไฟล์ · ✘ {err}": "Separated {k} of {n} files · ✘ {err}",
    "หยุดแล้ว (เสร็จ {k} จาก {n} ไฟล์)": "Stopped ({k} of {n} files done)",
    "✔ แยกเสียงเสร็จ {n} ไฟล์ บันทึกไว้ที่ {path}": "✔ Separated {n} files. Saved in {path}",
    "เลือกแบบไฟล์ แล้วกดดาวน์โหลด": "Choose a format, then press Download",
    "เลือกโมเดล แล้วกดแยกเสียง": "Choose a model, then press Separate",
    "ลากไฟล์เพลง/คลิปมาวาง หรือกดเลือกไฟล์ เพื่อแยกเสียงร้อง":
        "Drop a song or video file here, or choose a file, to separate the vocals",
    "เพลย์ลิสต์แยกเสียงไม่ได้ ไปที่ ดาวน์โหลด หรือเลือกไฟล์ในเครื่อง":
        "Playlists can't be separated. Use Download, or choose a file on this computer",
    # ตัวเลือกแบบไฟล์
    "ดีที่สุด": "Best",
    "  (เครื่องเก่าอาจเปิดไม่ได้)": "  (may not play on older devices)",
    "คุณภาพสูงสุด": "Highest quality",
    "แนะนำ": "Recommended",
    "ไฟล์เล็ก": "Small file",
    "เสียงต้นฉบับ ไม่แปลง (เร็วสุด)": "Original audio, not converted (fastest)",
    "ไม่บีบอัด เสียงไม่เสียคุณภาพเพิ่ม (ไฟล์ใหญ่)": "Uncompressed, no extra quality loss (large file)",
    "แปลงจากเสียงต้นฉบับ": "Converted from the original audio",
    "  (ต้องแปลงไฟล์ ใช้เวลานาน)": "  (needs converting, takes a while)",
    "คลิปที่เลือก": "Selected videos",
    "แม่นยำ": "Accurate",
    "เร็ว": "Fast",
    "แยกด้วย 2 โมเดลแล้วเฉลี่ยผล": "Separates with 2 models and averages the results",
    "แยกด้วยโมเดลตัวเดียว": "Separates with a single model",
    "เสียงสะอาดกว่าแบบเร็ว": "Cleaner than Fast",
    "ใช้เวลาน้อยที่สุด": "Takes the least time",
    "ปกติ": "Standard",
    "ละเอียด": "Detailed",
    # ข้อมูลลิงก์และการดาวน์โหลด
    "ยังไม่มีลิงก์ วางลิงก์ก่อนครับ": "No link yet. Paste a link first",
    "กำลังอ่านข้อมูลลิงก์…": "Reading the link…",
    "เพลย์ลิสต์ · {count} คลิป": "Playlist · {count} videos",
    "{n} ครั้ง": "{n} views",
    "ลิงก์นี้ไม่มีไฟล์ให้โหลด": "Nothing to download from this link",
    "✘ อ่านลิงก์ไม่ได้: ": "✘ Couldn't read the link: ",
    "กำลังโหลดและตัดช่วง {a} – {b}…  (วิดีโอต้องแปลงจุดตัด อาจใช้เวลาสักพัก)":
        "Downloading and trimming {a} – {b}…  (video cuts need re-encoding, this may take a while)",
    "เริ่มดาวน์โหลด…": "Starting download…",
    "ผู้ใช้กดหยุด": "Stopped by user",
    "เสียง": "audio",
    "ภาพ": "video",
    "คลิป {idx}/{n} · ": "Video {idx}/{n} · ",
    "กำลังโหลด{part}  {pct}%   {speed}   เหลือ {eta}": "Downloading {part}  {pct}%   {speed}   {eta} left",
    "กำลังรวม/แปลงไฟล์…": "Merging / converting…",
    "หาไฟล์เสียงที่โหลดมาไม่เจอ": "Couldn't find the downloaded audio",
    "หยุดแล้ว": "Stopped",
    "โหลดเสร็จบางส่วน มีบางคลิปที่โหลดไม่ได้": "Partly done: some videos couldn't be downloaded",
    "✔ ดาวน์โหลดเสร็จแล้ว": "✔ Download complete",
    "✘ ไม่สำเร็จ: ": "✘ Failed: ",
    "⚠ ไม่พบ ffmpeg: แปลง MP3 และรวมไฟล์ความชัดสูงจะทำไม่ได้ ให้รัน setup.bat":
        "⚠ ffmpeg not found: MP3 conversion and high-resolution merging won't work. Run setup.bat",
    # ลากไฟล์มาวาง
    "ปล่อยเพื่อแยกเสียงร้อง": "Drop to separate vocals",
    "ไฟล์เพลงหรือคลิป เช่น mp3 · m4a · wav · flac · mp4 · mkv · mov":
        "Song or video files such as mp3 · m4a · wav · flac · mp4 · mkv · mov",
    "ลากลิงก์ YouTube มาวางก็ได้ จะอ่านลิงก์ให้เลย": "You can drop a YouTube link too, it will be read right away",
    "รอให้งานที่ทำอยู่เสร็จก่อน": "Wait for the current job to finish",
    "กำลังทำงานอยู่ รอให้เสร็จก่อนแล้วค่อยลากไฟล์ใหม่": "Busy. Wait for the current job before dropping another file",
    "✘ {name} ไม่ใช่ไฟล์เพลงหรือคลิป": "✘ {name} is not a song or video file",
    "ลากมาได้แค่ไฟล์เพลง/คลิป หรือลิงก์ YouTube": "Only song/video files or YouTube links can be dropped",
    # แยกเสียง
    "ยังไม่ได้ติดตั้งตัวแยกเสียง": "Vocal separator not installed",
    "เลือกไฟล์เพลงหรือคลิป": "Choose a song or video file",
    "เพลง/คลิป": "Songs / videos",
    "ทุกไฟล์": "All files",
    "เตรียมไฟล์ {name}…": "Preparing {name}…",
    "เตรียมไฟล์เสียง…": "Preparing audio…",
    "เปิดไฟล์เสียงไม่ได้ ": "Couldn't open the audio file ",
    "กำลังดาวน์โหลดโมเดล AI (ครั้งแรกครั้งเดียว)": "Downloading the AI model (first time only)",
    "กำลังแยกเสียงร้องกับดนตรี": "Separating vocals and music",
    "กำลังเปิดตัวแยกเสียง (AI)…": "Starting the AI separator…",
    "กำลังเตรียมโมเดล AI… (ครั้งแรกต้องดาวน์โหลดโมเดล รอสักครู่)":
        "Preparing the AI model… (the first time it has to be downloaded, please wait)",
    "ตัวแยกเสียงหยุดทำงาน (รหัส {n})": "The separator stopped (code {n})",
    "กำลังเตรียมเครื่องเล่น…": "Preparing the player…",
    "✔ แยกเสียงเสร็จแล้ว":
        "✔ Separation done",
    "✘ แยกเสียงไม่สำเร็จ: ": "✘ Separation failed: ",
    "เปิดหน้าต่างฟังไม่ได้: {e}": "Couldn't open the player: {e}",
    # หน้าต่างผลการแยกเสียง
    "ผลการแยกเสียง": "Separation result",
    "ฟังเทียบ": "Listen",
    "ปรับเสียง": "Mix",
    "เสียงรวม": "Master",
    "ปุ่มลัด": "Presets",
    "บันทึก": "Save",
    "เสียงร้อง": "Vocals",
    "ดนตรี": "Music",
    "ต้นฉบับ": "Original",
    "ร้องตาม": "Sing-along",
    "แบบที่ปรับไว้": "Current mix",
    "ได้ยิน: ": "Hearing: ",
    "เงียบ": "Silence",
    "เสียงร้องอย่างเดียว": "Vocals only",
    "ดนตรีอย่างเดียว": "Music only",
    "เสียงร้อง {v}% · ดนตรี {m}%": "Vocals {v}% · music {m}%",
    "ยังไม่ได้บันทึก": "Not saved yet",
    "บันทึกไฟล์ที่เลือก": "Save selected",
    "กำลังบันทึก…": "Saving…",
    "ติ๊กเลือกอย่างน้อย 1 อย่างก่อน": "Tick at least one item first",
    "แบบที่ปรับไว้ตอนนี้เงียบทั้งหมด เพิ่มเสียงก่อนแล้วค่อยบันทึก": "The current mix is silent. Raise a level before saving",
    "บันทึกไม่ได้: {e}": "Couldn't save: {e}",
    "✔ บันทึกแล้ว: {names}": "✔ Saved: {names}",
    "✔ บันทึกไฟล์แยกเสียงแล้ว ({names})": "✔ Saved separated files ({names})",
    "เปิดโฟลเดอร์": "Open folder",
    "ยังไม่ได้บันทึกไฟล์ที่แยกไว้\nปิดเลยไหม? (ผลการแยกจะหายไป)":
        "The separated files haven't been saved.\nClose anyway? (the result will be lost)",
    "ปิดผลการแยกเสียงแล้ว (ไม่ได้บันทึก)": "Closed the separation result (not saved)",
    "เล่นไม่ได้: {e}": "Can't play: {e}",
    "ลิงก์นี้อยู่ในเพลย์ลิสต์": "This link is part of a playlist",
    "คลิปนี้คลิปเดียว": "Just this video",
    "ทั้งเพลย์ลิสต์": "Whole playlist",
    "ชื่อไฟล์": "File names",
    "ระบุลำดับ": "Numbered",
    "ชื่อเดิม": "Original",
    "{title}  ·  {n} คลิป": "{title}  ·  {n} videos",
    "จะโหลดคลิปเดียว หรือทั้งเพลย์ลิสต์?": "Download just this video, or the whole playlist?",
    "คลิปในเพลย์ลิสต์ · เลือก {n} จาก {total}": "Playlist videos · {n} of {total} selected",
    "เอาติ๊กออกทั้งหมด": "Clear all",
    "ดูไม่ได้ (คลิปส่วนตัวหรือถูกลบ)": "Unavailable (private or deleted)",
    "ยังไม่พร้อม": "Not ready",
    "ไฟล์ของตัวแยกเสียงไม่ครบ ให้ติดตั้งโปรแกรมใหม่อีกครั้ง":
        "Some separator files are missing. Please reinstall the program",
    "{label}…  {pct}%  ({got} / {total})": "{label}…  {pct}%  ({got} / {total})",
    "แบบที่เลือกต้องโหลดชุด AI เพิ่มก่อน": "this choice needs the AI pack first",
    "ส่วนเสริม": "Add-ons",
    "ยกเลิก": "Cancel",
    "ยกเลิกแล้ว": "Cancelled",
    "ขนาดราว {size}": "about {size}",
    "โมเดลแม่นยำ": "Accurate model",
    "แยกเสียงได้สะอาดกว่าโมเดลเร็ว": "Cleaner separation than the fast model",
    "ระดับละเอียด": "Detailed level",
    "ใช้หลายโมเดลช่วย ลบเสียงก้องและเสียงซ่าในเสียงร้อง": "Uses several models and removes reverb and noise from vocals",
    "ได้เสียงร้องหลัก เสียงประสาน และดนตรีแยกกัน": "Gives lead vocals, backing vocals and music separately",
    "{name}: กำลังโหลดชุด AI (ขั้น {i}/{n})": "{name}: downloading the AI pack (step {i}/{n})",
    "{name}: กำลังโหลดโมเดล (ขั้น {i}/{n})": "{name}: downloading the model (step {i}/{n})",
    "{name}: กำลังย่อโมเดล (ขั้น {i}/{n})": "{name}: compacting the model (step {i}/{n})",
    "✔ โหลด{name}แล้ว": "✔ {name} downloaded",
    "✘ โหลดส่วนเสริมไม่สำเร็จ: ": "✘ Add-on download failed: ",
    "ส่วนเสริมที่มี: {names}": "Add-ons: {names}",
    "ยังไม่มีส่วนเสริม โหลดเพิ่มได้ที่หน้าแยกเสียง": "No add-ons yet. Download them on the Separate page",
    "✘ อัปเดตไม่สำเร็จ: ": "✘ Update failed: ",
    "อัปเดต": "Update",
    "กำลังอัปเดต…": "Updating…",
    "กำลังอัปเดต": "Updating",
    "✔ อัปเดตแล้ว เปิดโปรแกรมใหม่เพื่อใช้รุ่นใหม่": "✔ Updated. Restart the program to use the new version",
    "อัปเดตแล้ว เปิดโปรแกรมใหม่เพื่อใช้รุ่นใหม่": "Updated. Restart the program to use the new version",
    "มีอัปเดตใหม่": "An update is available",
    "เป็นรุ่นล่าสุดแล้ว": "Up to date",
    "เช็กอัปเดต": "Check for updates",
    "กำลังเช็กอัปเดต…": "Checking for updates…",
    "มี Melodrop รุ่นใหม่ {v}": "Melodrop {v} is available",
    "เช็กไม่ได้ ตรวจการเชื่อมต่ออินเทอร์เน็ตแล้วลองใหม่": "Couldn't check. Check your internet connection and try again",
    "อัปเดต Melodrop": "Update Melodrop",
    "ดาวน์โหลดและติดตั้ง Melodrop {v}?\nโปรแกรมจะปิดเองตอนเริ่มติดตั้ง (การตั้งค่าและส่วนเสริมยังอยู่ครบ)":
        "Download and install Melodrop {v}?\nThe program closes when setup starts (settings and add-ons are kept)",
    "กำลังโหลด Melodrop {v}…  {pct}%": "Downloading Melodrop {v}…  {pct}%",
    "กำลังโหลด Melodrop {v}…": "Downloading Melodrop {v}…",
    "ประมวลผลด้วย NPU": "Process with NPU",
    "{name}: กำลังเตรียมโมเดลสำหรับการ์ดจอ (ขั้น {i}/{n})": "{name}: preparing the model for the graphics card (step {i}/{n})",
    "กำลังเตรียมโมเดลสำหรับการ์ดจอ… (ครั้งแรกครั้งเดียว ราว 1 นาที)": "Preparing the model for the graphics card… (first time only, about 1 min)",
    "ใช้ {npu} ช่วยแยกเสียงโหมดเร็ว เร็วกว่า CPU ราว 2-3 เท่า": "Uses {npu} for Fast mode, about 2-3x faster than CPU",
    "ประมวลผลด้วย NPU: กำลังโหลด": "Process with NPU: downloading",
    "ประมวลผลด้วย NPU: กำลังติดตั้ง…": "Process with NPU: installing…",
    "ไม่พบ NPU (อาจต้องอัปเดตไดรเวอร์ Intel NPU)": "NPU not found (the Intel NPU driver may need an update)",
    "AI แยกเสียง: พร้อม · ใช้ NPU": "AI separation: ready · using NPU",
    "พร้อม · ใช้ NPU": "Ready · using NPU",
    "แยกเสียงด้วย NPU (โหมดเร็ว · โมเดลอื่นใช้การ์ดจอหรือ CPU)": "Separating with the NPU (Fast mode · other models use the GPU or CPU)",
    "กำลังเตรียม NPU… (ครั้งแรกราว 30 วินาที ครั้งต่อไปเร็ว)": "Preparing the NPU… (about 30 s the first time, quick after that)",
    "มี Melodrop รุ่นใหม่ {v} · อัปเดตเฉพาะโปรแกรม ({s})": "Melodrop {v} is available · program only ({s})",
    "มี Melodrop รุ่นใหม่ {v} · ต้องโหลดชุดติดตั้งใหม่ ({s})": "Melodrop {v} is available · full setup needed ({s})",
    " + ตัวโหลด YouTube": " + YouTube downloader",
    "อัปเดตเป็น Melodrop {v}?\nโหลดเฉพาะส่วนที่เปลี่ยน ({s}) แล้วโปรแกรมจะเปิดใหม่เอง":
        "Update to Melodrop {v}?\nOnly the changed part is downloaded ({s}), then the program restarts",
    "กำลังอัปเดตตัวโหลด YouTube": "Updating the YouTube downloader",
    "ไฟล์อัปเดตไม่ตรงกับที่ประกาศไว้ ลองใหม่อีกครั้ง": "The update file doesn't match. Please try again",
    "ไฟล์อัปเดตไม่ถูกต้อง": "The update file is invalid",
    "โหลดไม่ครบ": "Download incomplete",
    "ลบเสียงก้องในเสียงร้อง": "Remove reverb from vocals",
    "ลบเสียงซ่าในเสียงร้อง": "Remove noise from vocals",
    "แยกเสียงร้องหลักออกจากเสียงประสาน": "Split lead vocals from backing vocals",
    "กำลังแยกซ้ำด้วยโมเดลที่ 2": "Separating again with a 2nd model",
    "กำลังลบเสียงก้อง": "Removing reverb",
    "กำลังลบเสียงซ่า": "Removing noise",
    "กำลังแยกเสียงประสาน": "Splitting backing vocals",
    " (ขั้น {i}/{n})": " (step {i}/{n})",
    "เสียงประสาน": "Backing vocals",
    "ร้อง": "vocals",
    "ประสาน": "backing",
    "คาราโอเกะ": "Karaoke",
    "ชนิดไฟล์": "File type",
    "แบบที่ปรับไว้ ({parts})": "Current mix ({parts})",
    " (มิกซ์ {parts})": " (mix {parts})",
    "ลากที่จับใต้คลื่นเสียงเพื่อเลือกช่วง": "Drag the handles under the waveform to pick a part",
    "ประเภทไฟล์": "File type",
    "MP4 วิดีโอ": "MP4 video",
    "ความละเอียด": "Resolution",
    "ประมาณ {s}": "About {s}",
    "ช่วงที่เลือก: ทั้งเพลง ({c})": "Selection: whole song ({c})",
    "ช่วงที่เลือก {a} – {b}  ({c})": "Selection {a} – {b}  ({c})",
    # ปรับคีย์ / ความเร็ว
    "คีย์": "Key",
    "ความเร็ว": "Speed",
    "คืนค่าเดิม": "Reset",
    "กำลังปรับเสียง…": "Adjusting…",
    "ความยาวใหม่ {t}": "New length {t}",
    "ปรับเสียงไม่ได้": "Couldn't adjust the audio",
    # ไฟล์ของฉัน
    "รีเฟรช": "Refresh",
    "ยังไม่มีไฟล์ในโฟลเดอร์นี้": "No files in this folder yet",
    "แสดงในโฟลเดอร์": "Show in folder",
    "แสดง 300 ไฟล์ล่าสุด จากทั้งหมด {n} ไฟล์": "Showing the latest 300 of {n} files",
    # ตั้งค่า
    "ที่บันทึกไฟล์": "Save location",
    "สีธีม": "Theme colour",
    "ภาษา": "Language",
    "ตัวแยกเสียงร้อง (AI)": "Vocal separator (AI)",
    "โฟลเดอร์โมเดล": "Model folder",
    "พร้อม · ใช้การ์ดจอ": "Ready · using the GPU",
    "พร้อม · ใช้ CPU": "Ready · using the CPU",
    "AI แยกเสียง: ยังไม่ติดตั้ง": "AI separator: not installed",
    "AI แยกเสียง: พร้อม · ใช้การ์ดจอ": "AI separator: ready · GPU",
    "AI แยกเสียง: พร้อม · ใช้ CPU": "AI separator: ready · CPU",
    "เครื่องมือ": "Tools",
    "รอให้งานที่ทำอยู่เสร็จก่อน แล้วค่อยเปลี่ยนสี": "Wait for the current job to finish before changing the theme",
    "รอให้งานที่ทำอยู่เสร็จก่อน แล้วค่อยเปลี่ยนภาษา": "Wait for the current job to finish before changing the language",
    # เมนูคลิกขวา
    "วาง": "Paste",
    "คัดลอก": "Copy",
    "ตัด": "Cut",
    "เลือกทั้งหมด": "Select all",
}



def apply_theme(name: str) -> str:
    name = name if name in THEMES else "lavender"
    globals().update(THEMES[name])
    return name


THEME = apply_theme("lavender")

CODECS = {"avc1": "H.264", "vp09": "VP9", "vp9": "VP9", "av01": "AV1", "hev1": "H.265", "hvc1": "H.265"}


def F(size=13, weight="normal"):
    return ctk.CTkFont(family=FONT, size=size, weight=weight)


def find_ffmpeg() -> str | None:
    """หา ffmpeg: bin/ffmpeg.exe > ใน PATH > ตัวที่มากับ imageio-ffmpeg (คัดลอกมาไว้ bin/)"""
    local = BIN_DIR / "ffmpeg.exe"
    if local.exists():
        return str(local)
    on_path = shutil.which("ffmpeg")
    if on_path:
        return on_path
    try:
        import imageio_ffmpeg

        BIN_DIR.mkdir(exist_ok=True)
        shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(), local)  # yt-dlp ต้องการชื่อ ffmpeg.exe
        return str(local)
    except Exception:
        return None


def human_size(n) -> str:
    if not n:
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return ""


def human_time(sec) -> str:
    if not sec:
        return ""
    sec = int(sec)
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def clock(sec: float) -> str:
    """เวลาแบบ 1:05 / 1:02:05 (แสดง 0:00 ได้ ต่างจาก human_time)"""
    sec = int(round(sec))
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def clock_ms(sec: float) -> str:
    """เวลาละเอียดถึงมิลลิวินาที: 00:43.250 / 1:02:03.250"""
    ms = int(round(max(sec, 0.0) * 1000))
    s, ms = divmod(ms, 1000)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f"{h}:{m:02d}:{s:02d}.{ms:03d}" if h else f"{m:02d}:{s:02d}.{ms:03d}"


def cut_label(cut: tuple[float, float]) -> str:
    """ช่วงเวลาในชื่อไฟล์ (ใช้ : ไม่ได้) ถ้าไม่มีเศษวินาทีก็ไม่ต้องใส่มิลลิวินาที"""
    exact = all(abs(t - round(t)) < 0.0005 for t in cut)
    f = clock if exact else clock_ms
    return f"{f(cut[0])}-{f(cut[1])}".replace(":", ".")


def parse_clock(text: str) -> float | None:
    """อ่านเวลา: '01:23.450' / '1:02:03.5' / '01.23.450' (นาที.วินาที.มิลลิวินาที) / '1.30' (นาที.วินาที) / '83' (วินาที)
    อ่านไม่ออก -> None"""
    t = text.strip().replace(" ", "").replace(",", ".")
    if not t:
        return None
    frac = 0.0
    if ":" in t:
        if "." in t:
            t, f = t.rsplit(".", 1)
            if not f.isdigit():
                return None
            frac = float("0." + f)
        parts = t.split(":")
    else:
        parts = t.split(".")
        if len(parts) >= 3:  # mm.ss.fff หรือ hh.mm.ss.fff
            f = parts.pop()
            if not f.isdigit():
                return None
            frac = float("0." + f)
    if len(parts) > 3 or not all(p.isdigit() for p in parts):
        return None
    sec = 0
    for p in parts:
        sec = sec * 60 + int(p)
    return sec + frac


def codec_name(vcodec: str) -> str:
    return CODECS.get((vcodec or "").split(".")[0], (vcodec or "?").split(".")[0].upper())


def fsize(f) -> int:
    return f.get("filesize") or f.get("filesize_approx") or 0


def res_label(h: int) -> tuple[str, str]:
    """(ข้อความหลัก, ป้ายเสริม)"""
    tag = {4320: "8K", 2160: "4K", 1440: "2K", 1080: "Full HD", 720: "HD"}.get(h, "")
    return f"{h}p", tag


# ---------- สร้างรายการแบบไฟล์จากข้อมูลวิดีโอ ----------
VIDEO_EXTS = ("mp4", "mkv", "webm")  # นามสกุลไฟล์ให้เลือกใต้ปุ่ม วิดีโอ/เสียง (ตัวแรก = ค่าเริ่มต้น)
AUDIO_EXTS = ("mp3", "m4a", "ogg", "wav")
AUDIO_KBPS = (("320", "คุณภาพสูงสุด"), ("192", "แนะนำ"), ("128", "ไฟล์เล็ก"))


def audio_options(aext: str, dur: float = 0, best_a: dict | None = None, note: str = "") -> list:
    """ตัวเลือกของแท็บเสียงตามนามสกุลที่เลือก  note = คำอธิบายแทน (เพลย์ลิสต์: "คลิปที่เลือก")"""
    name = aext.upper()
    if aext in ("mp3", "ogg"):  # บีบอัด: เลือกบิตเรต
        out = []
        for kbps, tip in AUDIO_KBPS:
            size = dur * int(kbps) * 1000 / 8 if dur else 0
            out.append({"kind": "audio", "codec": "vorbis" if aext == "ogg" else "mp3", "main": name,
                        "tag": f"{kbps} kbps", "detail": note or T(tip), "bytes": size,
                        "size": "~ " + human_size(size) if size else "", "bitrate": kbps})
        return out
    if aext == "wav":
        size = dur * 176400 if dur else 0  # 44.1 kHz 16 บิต สเตอริโอ
        return [{"kind": "audio", "codec": "wav", "main": name, "tag": "", "bytes": size,
                 "detail": note or T("ไม่บีบอัด เสียงไม่เสียคุณภาพเพิ่ม (ไฟล์ใหญ่)"),
                 "size": "~ " + human_size(size) if size else ""}]
    # m4a: เสียงต้นฉบับของ YouTube เป็น m4a อยู่แล้ว ไม่ต้องแปลง
    raw = bool(best_a) and best_a.get("ext") == "m4a"
    o = {"kind": "audio", "codec": "m4a", "main": name, "tag": f"{int(best_a.get('abr') or 0)} kbps" if raw else "",
         "detail": note or (T("เสียงต้นฉบับ ไม่แปลง (เร็วสุด)") if raw else T("แปลงจากเสียงต้นฉบับ")),
         "size": human_size(fsize(best_a)) if raw else "", "bytes": fsize(best_a) if raw else 0,
         "format": f"{best_a['format_id']}/ba[ext=m4a]/ba/b" if raw else "ba[ext=m4a]/ba/b"}
    return [o]


def options_for_video(info: dict, vext: str = "mp4", aext: str = "mp3") -> tuple[list, list]:
    fmts = info.get("formats") or []
    dur = info.get("duration") or 0
    web = vext == "webm"  # webm ใส่ได้แค่ VP9/AV1 + Opus: เลือกไฟล์ชุดนั้นก่อน จะได้ไม่ต้องแปลง

    # เสียง: สเตอริโอธรรมดา (ไม่เอา 5.1 / ac-3 / iamf) ไม่เอาแบบ DRC
    audios = [
        f for f in fmts
        if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")
        and (f.get("audio_channels") or 2) <= 2
        and (f.get("acodec") or "").split(".")[0] in ("mp4a", "opus", "vorbis", "mp3", "aac")
    ] or [f for f in fmts if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")]

    def a_key(f):
        note = (f.get("format_note") or "").lower() + (f.get("format_id") or "")
        return (f.get("language_preference") or 0, "drc" not in note, f.get("protocol") == "https", f.get("abr") or 0)

    m4a = [f for f in audios if (f.get("acodec") or "").startswith("mp4a")]
    best_m4a = max(m4a or audios, key=a_key) if audios else None
    best_a = max([f for f in audios if f.get("ext") == "webm"] or audios, key=a_key) if web and audios else best_m4a

    by_h: dict[int, dict] = {}
    for f in fmts:
        h = f.get("height")
        if not h or f.get("vcodec") in (None, "none"):
            continue
        # (webm: ไฟล์ webm ก่อน) > ไฟล์ตรง (https) ก่อนสตรีม m3u8 > fps สูง > H.264 > บิตเรตสูง
        key = (web and f.get("ext") == "webm", f.get("protocol") == "https", f.get("fps") or 0,
               codec_name(f.get("vcodec")) == "H.264", f.get("tbr") or 0)
        cur = by_h.get(h)
        if cur is None or key > cur[0]:
            by_h[h] = (key, f)

    video = []
    for h in sorted(by_h, reverse=True):
        f = by_h[h][1]
        has_audio = f.get("acodec") not in (None, "none")
        fid = f["format_id"] if has_audio or not best_a else f"{f['format_id']}+{best_a['format_id']}"
        size = fsize(f) + (0 if has_audio or not best_a else fsize(best_a))
        main, tag = res_label(h)
        fps = int(f.get("fps") or 0)
        codec = codec_name(f.get("vcodec"))
        detail = f"{vext.upper()} · {codec}" + (f" · {fps}fps" if fps > 30 else "")
        if web and f.get("ext") != "webm":
            detail += T("  (ต้องแปลงไฟล์ ใช้เวลานาน)")
        elif not web and codec in ("AV1", "VP9", "H.265"):
            detail += T("  (เครื่องเก่าอาจเปิดไม่ได้)")
        video.append({
            "kind": "video", "main": main, "tag": tag, "detail": detail, "bytes": size, "ext": vext,
            "size": ("~ " if not f.get("filesize") else "") + human_size(size) if size else "",
            "format": f"{fid}/bv*[height<={h}]+ba/b[height<={h}]/b",
        })
    return video, audio_options(aext, dur, best_m4a)


# แยกเสียงร้อง/ดนตรี: โมเดลของ audio-separator (ดาวน์โหลดอัตโนมัติครั้งแรกไว้ใน models/)
SEP_MODELS = [
    # ระดับ "ปกติ" ใช้โมเดลตัวเดียว  ระดับ "ละเอียด" ทำ extras ต่อ (ชื่อตรงกับที่ separate.py รับ)
    # points = คำอธิบายใต้ชื่อโมเดลของแต่ละระดับ
    {"kind": "sep", "main": "แม่นยำ", "tag": "MelBand RoFormer", "model": "vocals_mel_band_roformer.ckpt",
     "extras": ["ensemble", "dereverb", "denoise"],
     "points": {"normal": ["แยกด้วยโมเดลตัวเดียว", "เสียงสะอาดกว่าแบบเร็ว"],
                "fine": ["แยกด้วย 2 โมเดลแล้วเฉลี่ยผล", "ลบเสียงก้องในเสียงร้อง", "ลบเสียงซ่าในเสียงร้อง"]}},
    {"kind": "sep", "main": "เร็ว", "tag": "MDX-Net", "model": "UVR-MDX-NET-Inst_HQ_3.onnx",
     "extras": ["dereverb", "denoise"],
     "points": {"normal": ["แยกด้วยโมเดลตัวเดียว", "ใช้เวลาน้อยที่สุด"],
                "fine": ["แยกด้วยโมเดลตัวเดียว", "ลบเสียงก้องในเสียงร้อง", "ลบเสียงซ่าในเสียงร้อง"]}},
]
MODEL_EXTRAS = {m["model"]: m["extras"] for m in SEP_MODELS}
SEP_LEVELS = (("normal", "ปกติ"), ("fine", "ละเอียด"))

# ส่วนเสริม: โหลดเพิ่มในหน้าแยกเสียง (ต้องมีชุด AI = PyTorch ก่อน ถ้ายังไม่มีจะโหลดให้ด้วย)
# MB = ขนาดที่ต้องโหลด (โหลดเสร็จแปลงเป็น 16 บิต เหลือครึ่งเดียวบนเครื่อง)
MODEL_MB = {"vocals_mel_band_roformer.ckpt": 870, "model_bs_roformer_ep_317_sdr_12.9755.ckpt": 610,
            "dereverb_mel_band_roformer_anvuew_sdr_19.1729.ckpt": 870,
            "denoise_mel_band_roformer_aufr33_sdr_27.9959.ckpt": 870,
            "mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt": 870}
ADDONS = (
    ("accurate", "โมเดลแม่นยำ", "แยกเสียงได้สะอาดกว่าโมเดลเร็ว", ["vocals_mel_band_roformer.ckpt"]),
    ("fine", "ระดับละเอียด", "ใช้หลายโมเดลช่วย ลบเสียงก้องและเสียงซ่าในเสียงร้อง",
     ["model_bs_roformer_ep_317_sdr_12.9755.ckpt", "dereverb_mel_band_roformer_anvuew_sdr_19.1729.ckpt",
      "denoise_mel_band_roformer_aufr33_sdr_27.9959.ckpt"]),
    ("karaoke", "แยกเสียงร้องหลักออกจากเสียงประสาน", "ได้เสียงร้องหลัก เสียงประสาน และดนตรีแยกกัน",
     ["mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt"]),
)
PACK_MB = {"gpu": 2100, "cpu": 300}  # ชุด AI (PyTorch + ส่วนประกอบ)
# ส่วนเสริม NPU: OpenVINO (โหลดราว 87 MB ตัดส่วนที่ไม่ใช้แล้วเหลือราว 180 MB) ใช้กับโหมดเร็ว
NPU_PKG = "openvino==2026.5.0"
NPU_MB = 87
NPU_DROP = ("openvino_intel_gpu_plugin.dll", "openvino_tensorflow_frontend.dll", "openvino_tensorflow_lite_frontend.dll",
            "openvino_pytorch_frontend.dll", "openvino_gguf_frontend.dll", "openvino_paddle_frontend.dll",
            "openvino_jax_frontend.dll", "openvino_hetero_plugin.dll", "openvino_auto_batch_plugin.dll",
            "openvino_c.dll", "cache.json")


def mb_text(mb: float) -> str:
    return f"{mb / 1000:.1f} GB" if mb >= 1000 else f"{mb:.0f} MB"
MODEL_DIR = APP_DIR / "models"
NPU_DIR = APP_DIR / "npu"


def npu_ready() -> bool:
    return (NPU_DIR / "openvino" / "libs" / "openvino_intel_npu_plugin.dll").is_file()


def sep_detail(m: dict, level: str) -> str:
    return "\n".join("- " + T(x) for x in m["points"][level])


def options_for_sep(dur: float, level: str = "normal") -> list:
    size = dur * 320_000 / 8 * 2 if dur else 0  # MP3 320 kbps สองไฟล์
    return [dict(m, main=T(m["main"]), detail=sep_detail(m, level), size="")
            for m in SEP_MODELS]


def fast_ready() -> bool:
    """โหมดเร็วระดับปกติ: ใช้แค่ onnxruntime (มากับตัวลงเสมอ)"""
    return all(find_spec(m) for m in ("onnxruntime", "pygame", "soundfile"))


def full_ready() -> bool:
    """ชุด AI เพิ่ม (PyTorch + audio-separator) สำหรับโหมดแม่นยำ ระดับละเอียด และแยกเสียงประสาน"""
    import importlib

    importlib.invalidate_caches()
    return all(find_spec(m) for m in ("torch", "audio_separator"))


def safe_name(text: str, limit: int = 90) -> str:
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text or T("เสียง")).strip(" .")
    return re.sub(r"\s+", " ", text)[:limit] or T("เสียง")


def options_for_playlist(count: int, vext: str = "mp4", aext: str = "mp3") -> tuple[list, list]:
    video = []
    for h in (None, 1080, 720, 480, 360):
        main, tag = (T("ดีที่สุด"), "") if h is None else res_label(h)
        cap = f"[height<={h}]" if h else ""
        video.append({
            "kind": "video", "main": main, "tag": tag, "detail": f"{vext.upper()} · " + T("คลิปที่เลือก"),
            "size": "", "format": f"bv*{cap}+ba/b{cap}/b", "ext": vext,
        })
    return video, audio_options(aext, note=T("คลิปที่เลือก"))


# ---------- ข้อความแบบเบา ----------
# CTkLabel เป็นแคนวาสที่วาดใหม่ทุกครั้งที่ขนาดหน้าต่างเปลี่ยน (ช้ามาก)
# ข้อความที่ไม่มีมุมโค้งจึงใช้ tk.Label ธรรมดาแทน แล้วคูณขนาดตามสเกลจอเอง
SCALE = 1.0


def S(px: float) -> int:
    return round(px * SCALE)


def TF(size=13, weight="normal"):
    return (FONT, -S(size), weight)  # ค่าติดลบ = พิกเซล (ตรงกับที่ CTkFont ใช้)


def L(master, text="", size=13, weight="normal", color=None, bg=None, **kw):
    return tk.Label(master, text=text, font=TF(size, weight), fg=color or MUTED, bg=bg or BG, bd=0, padx=0, pady=0, **kw)


def Box(master, bg=None):
    return tk.Frame(master, bg=bg or BG, bd=0, highlightthickness=0)


def Rule(master, color=None, vertical=False):
    """เส้นคั่นบาง 1 px"""
    f = tk.Frame(master, bg=color or LINE, bd=0, highlightthickness=0)
    f.configure(**({"width": 1} if vertical else {"height": 1}))
    return f


SYMBOL = "Segoe UI Symbol"


class RailItem(tk.Frame):
    """ปุ่มในแถบเมนูข้าง: ไอคอนบน ชื่อล่าง"""

    def __init__(self, master, icon: str, text: str, command):
        super().__init__(master, bg=RAIL, bd=0, highlightthickness=1, highlightbackground=RAIL,
                         highlightcolor=RAIL, cursor="hand2")
        self.icon = tk.Label(self, text=icon, font=(SYMBOL, -S(20)), fg=MUTED, bg=RAIL, bd=0, cursor="hand2")
        self.icon.pack(pady=(S(9), 0))
        self.text = L(self, text, 11, color=MUTED, bg=RAIL, cursor="hand2")
        self.text.pack(pady=(S(2), S(8)))
        self.on = False
        for w in (self, self.icon, self.text):
            w.bind("<Button-1>", lambda _e: command())
            w.bind("<Enter>", lambda _e: self.hover(True))
            w.bind("<Leave>", lambda _e: self.hover(False))

    def paint(self, bg, fg, line, bold):
        self.configure(bg=bg, highlightbackground=line, highlightcolor=line)
        self.icon.configure(bg=bg, fg=fg)
        self.text.configure(bg=bg, fg=fg, font=TF(11, "bold" if bold else "normal"))

    def set_on(self, on: bool):
        self.on = on
        if on:
            self.paint(CARD, ACCENT, LINE2, True)
        else:
            self.paint(RAIL, MUTED, RAIL, False)

    def hover(self, h: bool):
        if not self.on:
            self.paint(LINE if h else RAIL, TEXT if h else MUTED, LINE if h else RAIL, False)


# ---------- กล่องรายการที่เลื่อนได้ ----------
class ScrollList(tk.Frame):
    """แทน CTkScrollableFrame ซึ่งสั่งวาดทั้งหน้าต่างใหม่ทุกครั้งที่แถบเลื่อนขยับ (ต้นเหตุที่หน้าต่างหน่วง)"""

    _wheel_bound = False

    def __init__(self, master, height: int, page: bool = False):
        """page=True: ใช้ห่อทั้งหน้า เนื้อหายืดเต็มความสูงที่มี และมีแถบเลื่อนเฉพาะตอนหน้าต่างเตี้ยกว่าเนื้อหา"""
        super().__init__(master, bg=BG, bd=0, highlightthickness=0)
        self.page = page
        self.THUMB, self.THUMB_HOVER = LINE2, MUTED
        self.canvas = tk.Canvas(self, bg=BG, bd=0, highlightthickness=0, height=S(height), yscrollincrement=S(24))
        self.bar = tk.Canvas(self, bg=BG, bd=0, highlightthickness=0, width=S(10), height=1)
        if not page:
            self.bar.pack(side="right", fill="y", padx=(S(4), 0))
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = Box(self.canvas)
        self.win = self.canvas.create_window(0, 0, anchor="nw", window=self.inner)
        self.thumb = self.bar.create_line(0, 0, 0, 0, width=S(6), capstyle="round", fill=self.THUMB)
        self.span = (0.0, 1.0)
        self.drag = None

        self.inner.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self.on_canvas)
        self.canvas.configure(yscrollcommand=self.set_span)
        self.bar.bind("<Configure>", lambda _e: self.draw_thumb())
        self.bar.bind("<Button-1>", self.press)
        self.bar.bind("<B1-Motion>", self.motion)
        self.bar.bind("<Enter>", lambda _e: self.bar.itemconfigure(self.thumb, fill=self.THUMB_HOVER))
        self.bar.bind("<Leave>", lambda _e: self.bar.itemconfigure(self.thumb, fill=self.THUMB))
        # ล้อเมาส์: ตัวจัดการเดียวทั้งโปรแกรม เลื่อนรายการที่อยู่ใต้เมาส์ (ซ้อนกันได้ ข้างในก่อน)
        if not ScrollList._wheel_bound:
            ScrollList._wheel_bound = True
            self.bind_all("<MouseWheel>", ScrollList.on_wheel, add="+")
        if page:
            self.fit_size = None
            self.after(200, self.watch)

    def on_canvas(self, e):
        self.canvas.itemconfigure(self.win, width=e.width)
        if self.page:
            self.fit()

    def fit(self):
        """ทั้งหน้า: ความสูงเนื้อหา = มากกว่าระหว่างพื้นที่ที่มี กับที่เนื้อหาต้องการ"""
        ch, rh = self.canvas.winfo_height(), self.inner.winfo_reqheight()
        self.fit_size = (ch, rh)
        self.canvas.itemconfigure(self.win, height=max(ch, rh))
        need = rh > ch + 1
        if need and not self.bar.winfo_manager():
            self.bar.pack(side="right", fill="y", padx=(S(2), S(2)), before=self.canvas)
        elif not need and self.bar.winfo_manager():
            self.bar.pack_forget()
            self.canvas.yview_moveto(0)

    def watch(self):
        """เนื้อหาเปลี่ยน (เปิด/ปิดส่วนต่าง ๆ) ความสูงที่ต้องการก็เปลี่ยน: ปรับให้เอง"""
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        if self.fit_size !=(self.canvas.winfo_height(), self.inner.winfo_reqheight()):
            self.fit()
        self.after(250, self.watch)

    @staticmethod
    def on_wheel(e):
        try:
            w = e.widget.winfo_toplevel().winfo_containing(e.x_root, e.y_root)
        except (tk.TclError, AttributeError, KeyError):
            return
        while w is not None:
            if isinstance(w, ScrollList) and w.scrollable():
                w.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")
                return "break"
            w = getattr(w, "master", None)

    def scrollable(self) -> bool:
        return self.span[1] - self.span[0] < 0.999

    def set_span(self, first, last):
        self.span = (float(first), float(last))
        self.draw_thumb()

    def draw_thumb(self):
        if not self.scrollable():
            self.bar.itemconfigure(self.thumb, state="hidden")
            return
        h = self.bar.winfo_height()
        x = self.bar.winfo_width() / 2
        r = S(3)
        y0, y1 = self.span[0] * h + r, max(self.span[1] * h - r, self.span[0] * h + r + S(16))
        self.bar.coords(self.thumb, x, y0, x, y1)
        self.bar.itemconfigure(self.thumb, state="normal")

    def press(self, e):
        h = max(self.bar.winfo_height(), 1)
        first, last = self.span
        if first * h <= e.y <= last * h:
            self.drag = (e.y, first)
        else:  # คลิกที่ราง: กระโดดไปตรงนั้น
            self.drag = None
            self.canvas.yview_moveto(e.y / h - (last - first) / 2)

    def motion(self, e):
        if self.drag:
            y, first = self.drag
            self.canvas.yview_moveto(first + (e.y - y) / max(self.bar.winfo_height(), 1))

    def to_top(self):
        self.canvas.yview_moveto(0)


# ---------- แถบเลือกช่วงเวลา (สองหัวจับ) ----------
class RangeSlider(tk.Canvas):
    """ลากหัวซ้าย = จุดเริ่ม หัวขวา = จุดจบ คลิกบนรางเพื่อย้ายหัวที่ใกล้ที่สุด"""

    MIN_GAP = 0.1  # วินาที

    def __init__(self, master, on_change, bg):
        super().__init__(master, height=S(34), bg=bg, bd=0, highlightthickness=0, cursor="hand2")
        self.on_change = on_change
        self.total = 1.0
        self.lo, self.hi = 0.0, 1.0
        self.pad = S(12)
        self.grab = None
        w = S(6)
        self.track = self.create_line(0, 0, 0, 0, width=w, capstyle="round", fill=LINE)
        self.sel = self.create_line(0, 0, 0, 0, width=w, capstyle="round", fill=ACCENT)
        r = S(9)
        self.knobs = [self.create_oval(0, 0, 0, 0, fill=CARD, outline=ACCENT, width=S(3)) for _ in range(2)]
        self.r = r
        self.bind("<Configure>", lambda _e: self.draw())
        self.bind("<Button-1>", self.press)
        self.bind("<B1-Motion>", self.motion)
        self.bind("<ButtonRelease-1>", lambda _e: self.release())

    def set(self, total: float, lo: float, hi: float):
        self.total = max(total, 1.0)
        self.lo, self.hi = lo, hi
        self.draw()

    def x_of(self, sec: float) -> float:
        span = max(self.winfo_width() - 2 * self.pad, 1)
        return self.pad + span * sec / self.total

    def sec_of(self, x: float) -> float:
        span = max(self.winfo_width() - 2 * self.pad, 1)
        return min(max((x - self.pad) / span * self.total, 0.0), self.total)

    def draw(self):
        y = self.winfo_height() / 2
        x0, x1 = self.x_of(self.lo), self.x_of(self.hi)
        self.coords(self.track, self.pad, y, self.winfo_width() - self.pad, y)
        self.coords(self.sel, x0, y, x1, y)
        for k, x in zip(self.knobs, (x0, x1)):
            self.coords(k, x - self.r, y - self.r, x + self.r, y + self.r)

    def press(self, e):
        # หัวที่ใกล้กว่าคือหัวที่จับ (ถ้าซ้อนกันอยู่ ดูว่าคลิกไปทางไหน)
        d0, d1 = abs(e.x - self.x_of(self.lo)), abs(e.x - self.x_of(self.hi))
        if abs(d0 - d1) < 1:
            self.grab = 0 if e.x < self.x_of(self.lo) else 1
        else:
            self.grab = 0 if d0 < d1 else 1
        self.motion(e)

    def motion(self, e):
        if self.grab is None:
            return
        s = round(self.sec_of(e.x), 1)
        gap = min(self.MIN_GAP, self.total)
        if self.grab == 0:
            self.lo = min(s, self.hi - gap)
        else:
            self.hi = max(s, self.lo + gap)
        self.lo, self.hi = max(self.lo, 0.0), min(self.hi, self.total)
        self.draw()
        self.on_change(self.lo, self.hi)

    def release(self):
        self.grab = None


# ---------- แถวตัวเลือก ----------
class OptionRow(tk.Frame):
    # กรอบเหลี่ยมของ Tk: CTkFrame มุมโค้งต้องวาดใหม่ทุกครั้งที่ขยายหน้าต่าง แถวละ ~3ms
    def __init__(self, master, opt: dict, tab: str, on_pick):
        super().__init__(master, bg=CARD, bd=0, highlightthickness=S(2), highlightbackground=LINE, highlightcolor=LINE)
        self.opt = opt
        self.tab = tab
        sep = "\n" if "\n" in opt["detail"] else "   "  # คำอธิบายหลายบรรทัด: ชื่อโมเดลอยู่บรรทัดแรก
        line = (f"{opt['tag']}{sep}" if opt.get("tag") else "") + opt["detail"]
        self.dot = L(self, "○", 16, color=MUTED, bg=CARD, width=2)
        self.main = L(self, opt["main"], 15, "bold", color=TEXT, bg=CARD, anchor="w")
        self.size = L(self, opt.get("size", ""), 12, bg=CARD)
        if TILES:  # การ์ด: บรรทัดบน ชื่อ+ขนาด บรรทัดล่าง รายละเอียด
            self.grid_columnconfigure(1, weight=1)
            self.dot.grid(row=0, column=0, padx=(S(12), S(4)), pady=(S(12), 0))
            self.main.configure(font=TF(17, "bold"))
            self.main.grid(row=0, column=1, sticky="w", pady=(S(12), 0))
            self.size.grid(row=0, column=2, padx=S(14), pady=(S(12), 0))
            self.sub = L(self, line, 12, bg=CARD, anchor="w", justify="left", wraplength=S(270))
            self.sub.grid(row=1, column=1, columnspan=2, sticky="w", pady=(S(2), S(12)), padx=(0, S(10)))
        else:
            self.grid_columnconfigure(2, weight=1)
            self.dot.grid(row=0, column=0, padx=(S(14), S(6)), pady=S(11))
            self.main.grid(row=0, column=1, sticky="w")
            self.grid_columnconfigure(1, minsize=S(76))
            self.sub = L(self, line, 12, bg=CARD, anchor="w")
            self.sub.grid(row=0, column=2, sticky="w", padx=(S(6), 0))
            self.size.grid(row=0, column=3, padx=S(14))
        self.labels = (self.dot, self.main, self.sub, self.size)
        self.frac = 1.0
        for w in (self,) + self.labels:
            w.bind("<Button-1>", lambda _e: on_pick(self))

    def set_detail(self, detail: str):
        self.opt["detail"] = detail
        sep = "\n" if "\n" in detail else "   "
        self.sub.configure(text=(f"{self.opt['tag']}{sep}" if self.opt.get("tag") else "") + detail)

    def set_selected(self, on: bool):
        bg = CARD_SEL if on else CARD
        line = ACCENT if on else LINE
        self.configure(bg=bg, highlightbackground=line, highlightcolor=line)
        for w in self.labels:
            w.configure(bg=bg)
        self.dot.configure(text="●" if on else "○", fg=ACCENT if on else MUTED)

    def set_fraction(self, frac: float):
        """ตัดช่วง: ขนาดไฟล์โดยประมาณตามสัดส่วนเวลาที่เลือก"""
        b = self.opt.get("bytes")
        if not b or abs(frac - self.frac) < 1e-9:
            return
        self.frac = frac
        self.size.configure(text=self.opt.get("size", "") if frac >= 1 else "~ " + human_size(b * frac))


# ---------- หน้าต่างฟังผลการแยกเสียง ----------
def load_pcm(ffmpeg: str, path: str, sr: int = 44100, af: str = ""):
    """ถอดเสียงเป็นสเตอริโอ 16 บิต (n, 2) ไว้เล่นพร้อมกันหลายแทร็ก  af = ตัวกรอง ffmpeg (ปรับคีย์/ความเร็ว)"""
    import numpy as np

    if not af:  # ผลแยกเป็น WAV 16 บิต 44.1 kHz อยู่แล้ว: อ่านตรง ๆ ไม่ต้องเปิด ffmpeg
        try:
            import soundfile as sf

            with sf.SoundFile(path) as f:
                if f.samplerate == sr and f.channels == 2 and f.subtype == "PCM_16":
                    return f.read(dtype="int16")
        except Exception:
            pass
    no_win = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    r = subprocess.run([ffmpeg, "-v", "quiet", "-i", path] + (["-af", af] if af else [])
                       + ["-ac", "2", "-ar", str(sr), "-f", "s16le", "-"], capture_output=True, creationflags=no_win)
    a = np.frombuffer(r.stdout, dtype=np.int16)
    return a[: a.size // 2 * 2].reshape(-1, 2)


def load_pcms(ffmpeg: str, files: dict, afs: dict | None = None) -> dict:
    """ถอดเสียงทุกส่วนพร้อมกัน (ส่วนละเธรด)  afs = ตัวกรองของแต่ละส่วน"""
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max(len(files), 1)) as ex:
        return dict(zip(files, ex.map(lambda k: load_pcm(ffmpeg, files[k], af=(afs or {}).get(k, "")), list(files))))


# ---------- ปรับคีย์ / ความเร็วเพลง (หน้าต่างผลการแยกเสียง) ----------
SEMI_MAX = 12  # ครึ่งเสียง ขึ้น/ลงได้ไม่เกิน 1 ช่วงคู่แปด
TEMPO_MIN, TEMPO_MAX, TEMPO_STEP = 50, 150, 5  # เปอร์เซ็นต์
_RUBBER: dict = {}


def has_rubberband(ffmpeg: str) -> bool:
    """ffmpeg ตัวนี้มีตัวปรับคีย์คุณภาพสูง (rubberband) ไหม (ถามครั้งเดียว)"""
    if ffmpeg not in _RUBBER:
        no_win = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            r = subprocess.run([ffmpeg, "-hide_banner", "-filters"], capture_output=True, timeout=15,
                               creationflags=no_win)
            _RUBBER[ffmpeg] = b" rubberband " in r.stdout
        except Exception:
            _RUBBER[ffmpeg] = False
    return _RUBBER[ffmpeg]


def tune_filter(semi: int, tempo: float, rubber: bool = False, sr: int = 44100) -> str:
    """ตัวกรอง ffmpeg ปรับคีย์ semi ครึ่งเสียง และความเร็ว tempo เท่า (1.0 = เดิม)  ไม่ได้ปรับ = ข้อความว่าง
    rubber=True ใช้ rubberband: เสียงดีกว่าแต่ช้ากว่าราว 25 เท่า (ใช้ตอนบันทึก)  False ใช้ตัวกรองพื้นฐาน เร็ว (ใช้ตอนฟัง)"""
    if not semi and abs(tempo - 1) < 1e-6:
        return ""
    ratio = 2 ** (semi / 12)
    if rubber:
        return f"rubberband=pitch={ratio:.6f}:tempo={tempo:.4f}:pitchq=quality"
    parts, t = [], tempo
    if semi:  # เล่นเร็ว/ช้าลงให้คีย์เปลี่ยน (ความเร็วเปลี่ยนตาม) แล้วใช้ atempo ดึงความเร็วกลับ
        parts += [f"aresample={sr}", f"asetrate={sr * ratio:.2f}", f"aresample={sr}"]
        t = tempo / ratio
    while t > 2.0:  # atempo รับได้ครั้งละ 0.5-2 เท่า
        parts.append("atempo=2.0")
        t /= 2.0
    while t < 0.5:
        parts.append("atempo=0.5")
        t /= 0.5
    if abs(t - 1) > 1e-6:
        parts.append(f"atempo={t:.6f}")
    return ",".join(parts)


def tune_label(semi: int, tempo: int) -> str:
    """ที่ปรับไว้แบบสั้น ๆ ไว้ใส่ชื่อไฟล์ เช่น "คีย์+2 110%"  ไม่ได้ปรับ = ข้อความว่าง"""
    parts = ([T("คีย์") + f"{semi:+d}"] if semi else []) + ([f"{tempo}%"] if tempo != 100 else [])
    return " ".join(parts)


def pcm_peaks(a, n: int = 1600):
    """ความดังเป็นช่วง ๆ ไว้วาดเส้นเสียง"""
    import numpy as np

    if len(a) < n:
        return np.zeros(n, dtype=np.float32)
    m = np.abs(a).max(axis=1).astype(np.float32)
    k = m.size // n
    return m[: k * n].reshape(n, k).max(axis=1)


def blend(c1: str, c2: str, t: float) -> str:
    """ผสมสี c1 กับ c2 (t = สัดส่วนของ c2)"""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def hear_text(v: int, m: int) -> str:
    if v < 3 and m < 3:
        return T("เงียบ")
    if v >= 97 and m >= 97:
        return T("ต้นฉบับ")
    if m < 3:
        return T("เสียงร้องอย่างเดียว")
    if v < 3:
        return T("ดนตรีอย่างเดียว")
    return T("เสียงร้อง {v}% · ดนตรี {m}%", v=v, m=m)


class StepWedge(tk.Canvas):
    """แถบปรับเสียงทรงเนิน: แท่งสูงขึ้นทีละขั้นไปทางขวา คลิก/ลาก/ล้อเมาส์/ลูกศร"""

    def __init__(self, master, value, color, on_change, w=220, h=44, n=14, bg=None):
        super().__init__(master, width=S(w), height=S(h), bg=bg or CARD, bd=0, highlightthickness=0,
                         cursor="hand2", takefocus=1)
        self.n, self.value, self.color, self.on_change = n, int(value), color, on_change
        W, H, pad, gap = S(w), S(h), S(2), max(S(3), 2)
        bw = (W - 2 * pad - gap * (n - 1)) / n
        self.pad, self.W = pad, W
        self.bars = []
        for i in range(n):
            x0 = pad + i * (bw + gap)
            bh = (H - 2 * pad) * (i + 1) / n
            self.bars.append(self.create_rectangle(x0, H - pad - bh, x0 + bw, H - pad, width=0))
        self.bind("<Button-1>", self.press)
        self.bind("<B1-Motion>", self.press)
        self.bind("<Left>", lambda _e: self.set(self.value - 5))
        self.bind("<Right>", lambda _e: self.set(self.value + 5))
        self.bind("<MouseWheel>", lambda e: (self.set(self.value + (5 if e.delta > 0 else -5)), "break")[1])
        self.paint()

    def press(self, e):
        self.focus_set()
        frac = (e.x - self.pad) / max(self.W - 2 * self.pad, 1)
        self.set(round(min(max(frac, 0.0), 1.0) * 100))

    def set(self, v, notify: bool = True):
        v = int(min(max(v, 0), 100))
        if v == self.value:
            return
        self.value = v
        self.paint()
        if notify:
            self.on_change(v)

    def paint(self):
        lit = round(self.value / 100 * self.n)
        for i, b in enumerate(self.bars):
            self.itemconfigure(b, fill=self.color if i < lit else LINE2)


class MixWave(tk.Canvas):
    """เส้นเสียงรวมสองสี: ดนตรีอยู่ล่าง เสียงร้องซ้อนบน สูงตามความดังที่ตั้งไว้
    มีกรอบเลือกช่วง (นอกกรอบจะจางลง): ที่จับซ้าย/ขวาอยู่แถบใต้คลื่นเสียง
    คลิกบนคลื่นเสียง = เล่นตรงนั้นเสมอ (ไม่โดนกรอบ)"""

    def __init__(self, master, layers, on_click, on_select=None, min_gap=0.02, height=110, bg=None):
        """layers = [(คีย์, peaks, สี), ...] เรียงจากชั้นล่างขึ้นบน  height = ความสูงส่วนคลื่นเสียง"""
        bg = bg or BG
        self.wh, self.rail = S(height), S(26)  # คลื่นเสียง / แถบที่จับด้านล่าง
        self.bgc = bg
        super().__init__(master, height=self.wh + self.rail, bg=bg, bd=0, highlightthickness=0, cursor="hand2")
        top = max([float(p.max()) for _k, p, _c in layers] + [1.0])
        self.order = [k for k, _p, _c in layers]
        self.src = {k: p / top for k, p, _c in layers}
        self.gain = {k: 1.0 for k in self.order}
        # สี: เล่นไปแล้ว / ยังไม่เล่น / อยู่นอกกรอบ
        self.cols = {k: (c, blend(c, bg, 0.62), blend(c, bg, 0.88)) for k, _p, c in layers}
        self.items: dict[str, list] = {k: [] for k in self.order}
        self.amps: dict = {}
        self.frac, self.step, self.head = 0.0, S(3), None
        self.sel = [0.0, 1.0]
        self.min_gap = min_gap
        self.on_click, self.on_select = on_click, on_select
        self.grab = None
        self.state: list = []  # สีปัจจุบันของแต่ละแท่ง (ไว้เปลี่ยนเฉพาะแท่งที่สีเปลี่ยน)
        self.bind("<Configure>", lambda _e: self.build())
        self.bind("<Button-1>", self.press)
        self.bind("<B1-Motion>", self.drag)
        self.bind("<ButtonRelease-1>", lambda _e: setattr(self, "grab", None))
        self.bind("<Motion>", self.hover)

    def build(self):
        import numpy as np

        self.delete("all")
        w, h = self.winfo_width(), self.wh
        n = max(w // self.step, 1)
        for k in self.order:
            edges = (np.arange(n) * len(self.src[k]) / n).astype(int)
            self.amps[k] = np.maximum.reduceat(self.src[k], edges)
            self.items[k] = [self.create_line(0, 0, 0, 0, width=max(S(2), 1)) for _ in range(n)]
        self.state = [None] * n
        self.head = self.create_line(0, 0, 0, h, width=S(2), fill=TEXT)
        # กรอบ: เส้นบน/ล่าง/ซ้าย/ขวา บนคลื่นเสียง + ที่จับในแถบด้านล่าง
        lw = max(S(2), 2)
        self.f_top = self.create_line(0, 0, 0, 0, width=lw, fill=TEXT)
        self.f_bot = self.create_line(0, 0, 0, 0, width=lw, fill=TEXT)
        self.f_left = self.create_line(0, 0, 0, 0, width=lw, fill=TEXT)
        self.f_right = self.create_line(0, 0, 0, 0, width=lw, fill=TEXT)
        self.r_line = self.create_line(0, 0, 0, 0, width=lw, fill=LINE2)
        self.h_left = self.create_line(0, 0, 0, 0, width=S(15), fill=TEXT, capstyle="round")
        self.h_right = self.create_line(0, 0, 0, 0, width=S(15), fill=TEXT, capstyle="round")
        self.g_left = [self.create_line(0, 0, 0, 0, fill=self.bgc) for _ in range(2)]
        self.g_right = [self.create_line(0, 0, 0, 0, fill=self.bgc) for _ in range(2)]
        self.heights()
        self.draw_frame()
        self.paint(self.frac)

    def set_height(self, h: int):
        """ความสูงส่วนคลื่นเสียง (Configure จะวาดใหม่ให้เอง)"""
        if h != self.wh:
            self.wh = h
            self.configure(height=h + self.rail)

    def set_gains(self, gains: dict):
        self.gain = dict(gains)
        self.heights()

    def heights(self):
        mid = self.wh / 2
        for k, items in self.items.items():
            g = self.gain[k]
            for i, (it, a) in enumerate(zip(items, self.amps.get(k, []))):
                half = max(float(a) * g * (mid - 4), 0.5)
                x = i * self.step + 1
                self.coords(it, x, mid - half, x, mid + half)

    def draw_frame(self):
        if self.head is None:
            return
        w, h = self.winfo_width(), self.wh
        x0, x1 = self.sel[0] * w, self.sel[1] * w
        e0, e1 = max(x0, 1), min(x1, w - 1)  # เส้นขอบไม่หลุดขอบภาพตอนอยู่สุดซ้าย/ขวา
        self.coords(self.f_top, x0, 1, x1, 1)
        self.coords(self.f_bot, x0, h - 1, x1, h - 1)
        self.coords(self.f_left, e0, 0, e0, h)
        self.coords(self.f_right, e1, 0, e1, h)
        # ที่จับ: แคปซูลในแถบล่าง (อยู่ในจอเสมอแม้กรอบชนขอบ)
        r = S(8)
        g0, g1 = min(max(x0, r), w - r), min(max(x1, r), w - r)
        top, bot = h + S(6), h + self.rail - S(6)
        self.coords(self.r_line, g0, (top + bot) / 2, g1, (top + bot) / 2)
        self.coords(self.h_left, g0, top, g0, bot)
        self.coords(self.h_right, g1, top, g1, bot)
        for g, xc in ((self.g_left, g0), (self.g_right, g1)):
            for j, dx in enumerate((-1.5, 1.5)):
                self.coords(g[j], xc + dx, (top + bot) / 2 - S(4), xc + dx, (top + bot) / 2 + S(4))

    def paint(self, frac: float):
        self.frac = frac
        n = len(self.items[self.order[0]])
        if not n:
            return
        lo, hi = self.sel
        cut = frac * n
        for i in range(n):
            f = (i + 0.5) / n
            st = 2 if f < lo or f > hi else 0 if i < cut else 1
            if self.state[i] != st:
                self.state[i] = st
                for k, items in self.items.items():
                    self.itemconfigure(items[i], fill=self.cols[k][st])
        x = frac * self.winfo_width()
        self.coords(self.head, x, 0, x, self.wh)

    def set_selection(self, lo: float, hi: float):
        self.sel = [lo, hi]
        self.draw_frame()
        self.paint(self.frac)

    # ----- เมาส์ -----
    def edge_at(self, x: float, y: float):
        """แถบล่าง: ขอบที่ใกล้ที่สุด (0 ซ้าย / 1 ขวา)  บนคลื่นเสียง: None"""
        if y < self.wh:
            return None
        w = max(self.winfo_width(), 1)
        d0, d1 = abs(x - self.sel[0] * w), abs(x - self.sel[1] * w)
        if d0 == d1:  # สองขอบซ้อนกัน: ไปทางที่ลาก
            return 0 if x < self.sel[0] * w else 1
        return 0 if d0 < d1 else 1

    def hover(self, e):
        self.configure(cursor="sb_h_double_arrow" if e.y >= self.wh else "hand2")

    def press(self, e):
        self.grab = self.edge_at(e.x, e.y)
        if self.grab is None:
            self.on_click(min(max(e.x / max(self.winfo_width(), 1), 0.0), 1.0))
        else:
            self.drag(e)  # คลิกบนแถบ: ขอบที่ใกล้สุดย้ายมาตรงนั้นเลย

    def drag(self, e):
        if self.grab is None:
            return
        f = min(max(e.x / max(self.winfo_width(), 1), 0.0), 1.0)
        lo, hi = self.sel
        if self.grab == 0:
            lo = min(f, hi - self.min_gap)
        else:
            hi = max(f, lo + self.min_gap)
        self.set_selection(max(lo, 0.0), min(hi, 1.0))
        if self.on_select:
            self.on_select(*self.sel)


class VideoView(tk.Canvas):
    """ภาพจากคลิปในหน้าต่างผล: ffmpeg ถอดเป็นภาพเล็กส่งมาทางท่อ แสดงตามเวลาของเสียงที่เล่นอยู่
    หยุดเล่น/คลิกเลือกเวลา = ภาพเดียวตรงเวลานั้น"""

    FPS = 25
    AHEAD = 10  # ภาพที่ถอดรอไว้ล่วงหน้า (เต็มแล้ว ffmpeg รอ ไม่กินแรงเครื่อง)

    def __init__(self, master, ffmpeg: str, src: str, w: int, h: int):
        super().__init__(master, width=w, height=h, bg="#000000", bd=0, highlightthickness=0)
        self.ffmpeg, self.src, self.W, self.H = ffmpeg, src, w, h
        self.img = self.create_image(0, 0, anchor="nw")
        self.chip = self.create_rectangle(0, 0, 0, 0, fill="#000000", outline="", state="hidden")
        self.chip_txt = self.create_text(S(14), h - S(12), anchor="w", fill="#ffffff", font=TF(11, "bold"),
                                         state="hidden")
        self.photo = None
        self.gen = 0
        self.proc = None
        self.q: queue.Queue = queue.Queue(maxsize=self.AHEAD)
        self.frames: list = []
        self.playing = False
        self.still_at = None

    def spawn(self, at: float, one: bool):
        self.stop_stream()
        gen = self.gen
        W, H = self.W, self.H
        vf = (f"fps={self.FPS},scale={W}:{H}:force_original_aspect_ratio=decrease,"
              f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black")
        cmd = [self.ffmpeg, "-v", "error", "-nostdin", "-ss", f"{max(at, 0):.3f}", "-i", self.src, "-an", "-sn",
               "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24"] + (["-frames:v", "1"] if one else []) + ["-"]
        no_win = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                         stdin=subprocess.DEVNULL, creationflags=no_win)
        except OSError:
            return
        threading.Thread(target=self.read, args=(self.proc, gen, at), daemon=True).start()

    def read(self, proc, gen: int, at: float):
        size, i = self.W * self.H * 3, 0
        try:
            while gen == self.gen:
                data = proc.stdout.read(size)
                if len(data) < size:
                    break
                item = (gen, at + i / self.FPS, data)
                i += 1
                while gen == self.gen:
                    try:
                        self.q.put(item, timeout=0.2)
                        break
                    except queue.Full:
                        continue
        except (OSError, ValueError):
            pass

    def stop_stream(self):
        self.gen += 1  # เธรดอ่านภาพของรอบเก่าเลิกเอง
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.kill()
            except OSError:
                pass
        self.proc = None
        self.frames = []
        while True:
            try:
                self.q.get_nowait()
            except queue.Empty:
                break

    def set_size(self, w: int, h: int):
        """ระหว่างลาก: เปลี่ยนกรอบ หยุดถอดภาพขนาดเก่า (ปล่อยเมาส์แล้วค่อยเรียก refresh)"""
        if (w, h) == (self.W, self.H):
            return
        self.stop_stream()
        self.W, self.H = w, h
        self.configure(width=w, height=h)
        self.coords(self.chip_txt, S(14), h - S(12))
        self.itemconfigure(self.chip, state="hidden")

    def refresh(self, at: float, playing: bool):
        if playing:
            self.play(at)
        else:
            self.still_at = None
            self.still(at)

    def play(self, at: float):
        self.playing, self.still_at = True, None
        self.spawn(at, one=False)

    def pause(self):
        self.playing = False
        self.stop_stream()

    def still(self, at: float):
        if self.still_at is not None and abs(self.still_at - at) < 0.02:
            return
        self.playing, self.still_at = False, at
        self.spawn(at, one=True)

    def update_to(self, pos: float):
        """เรียกถี่ ๆ จากหน้าต่างผล: แสดงภาพที่ตรงกับเวลาที่เล่นอยู่"""
        while len(self.frames) < self.AHEAD:
            try:
                gen, t, data = self.q.get_nowait()
            except queue.Empty:
                break
            if gen == self.gen:
                self.frames.append((t, data))
        if not self.frames:
            return
        if self.playing:
            show = None
            while self.frames and self.frames[0][0] <= pos + 0.02:
                show = self.frames.pop(0)
            if show:
                self.show(*show)
        else:
            self.show(*self.frames[-1])
            self.frames = []

    def show(self, t: float, data: bytes):
        from PIL import Image, ImageTk

        if len(data) != self.W * self.H * 3:  # ภาพขนาดเก่า (เพิ่งเปลี่ยนขนาด)
            return
        self.photo = ImageTk.PhotoImage(Image.frombytes("RGB", (self.W, self.H), data))
        self.itemconfigure(self.img, image=self.photo)
        self.itemconfigure(self.chip_txt, text=clock(t), state="normal")
        x0, y0, x1, y1 = self.bbox(self.chip_txt)
        self.coords(self.chip, x0 - S(6), y0 - S(2), x1 + S(6), y1 + S(2))
        self.itemconfigure(self.chip, state="normal")
        self.tag_raise(self.chip_txt)

    def close(self):
        self.stop_stream()


class Player(ctk.CTkToplevel):
    """ฟังผลการแยก: เล่นเสียงร้องกับดนตรีพร้อมกัน ปรับความดังแยกกัน แล้วเลือกบันทึก"""

    ORDER = ("vocals", "backing", "music")  # backing = เสียงประสาน (มีเมื่อเปิด "แยกเสียงร้องหลักกับเสียงประสาน")
    NAMES = {"vocals": "เสียงร้อง", "backing": "เสียงประสาน", "music": "ดนตรี"}
    SHORT = {"vocals": "ร้อง", "backing": "ประสาน", "music": "ดนตรี"}  # ใช้ในชื่อไฟล์มิกซ์
    PRESETS = (("ต้นฉบับ", {"vocals": 100, "backing": 100, "music": 100}),
               ("เสียงร้อง", {"vocals": 100, "backing": 100, "music": 0}),
               ("ดนตรี", {"vocals": 0, "backing": 0, "music": 100}),
               ("ร้องตาม", {"vocals": 25, "backing": 100, "music": 100}),
               ("คาราโอเกะ", {"vocals": 0, "backing": 100, "music": 100}))
    FORMATS = ("MP3", "WAV", "FLAC")
    SR = 44100

    def __init__(self, app, base: str, files: dict, pcm: dict, peaks: dict, duration: float, temp_dir: str,
                 video: str | None = None):
        super().__init__(fg_color=BG)
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        import pygame

        self.pg = pygame
        got = pygame.mixer.get_init()
        if got and (got[0] != self.SR or got[2] != 2):
            pygame.mixer.quit()
            got = None
        if not got:
            pygame.mixer.init(frequency=self.SR, size=-16, channels=2, buffer=2048)
        self.KEYS = tuple(k for k in self.ORDER if k in files)
        self.color = {"vocals": ACCENT, "backing": blend(ACCENT, MUSIC, 0.5), "music": MUSIC}
        # ไม่มีเสียงประสาน: ปุ่มลัดคาราโอเกะซ้ำกับ "ดนตรี" ไม่ต้องแสดง
        self.presets = [p for p in self.PRESETS if "backing" in self.KEYS or p[0] != "คาราโอเกะ"]
        self.chans = {k: pygame.mixer.Channel(i) for i, k in enumerate(self.KEYS)}
        self.app, self.base, self.files, self.pcm, self.temp_dir = app, base, files, pcm, temp_dir
        self.total = max(duration, 0.1)
        self.level = {k: 100 for k in self.KEYS}
        self.muted = {k: False for k in self.KEYS}
        self.solo = {k: False for k in self.KEYS}
        # ต้นทางเป็นวิดีโอ: บันทึกเป็น MP4 (ภาพเดิม + เสียงที่แยก) ได้ด้วย
        self.video_src = video
        self.formats = (("MP4",) if video else ()) + self.FORMATS
        self.fmt = app.sep_format if app.sep_format in self.formats else "MP3"
        if video and app.sep_out == "video":
            self.fmt = "MP4"
        self.mvol = app.volume
        self.unmuted = app.volume or 40
        self.playing, self.base_pos, self.t0 = False, 0.0, 0.0
        self.saved, self.saving = False, None
        # ปรับคีย์/ความเร็ว: semi = ครึ่งเสียง, tempo = เปอร์เซ็นต์ (ที่ตั้งไว้)  rate = ความเร็วของเสียงที่โหลดอยู่ตอนนี้
        # เวลาทุกอย่างในหน้าต่างนี้ (ตำแหน่งเล่น กรอบเลือกช่วง) ยังเป็นเวลาของเพลงเดิม
        self.semi, self.tempo, self.rate = 0, 100, 1.0
        self.tune_gen, self.tune_job, self.tuning = 0, None, False
        self.tune_out: queue.Queue = queue.Queue()

        self.folder = app.sep_folder
        self.chip_on: dict = {}
        self.title(T("ผลการแยกเสียง"))
        if ICON_FILE.exists():  # CTkToplevel ตั้งไอคอนของตัวเองหลังเปิด 200 ms จึงตั้งทับทีหลัง
            self.after(250, lambda: self.iconbitmap(str(ICON_FILE)))
        self.geometry("980x840" if video else "880x800")
        self.transient(app)
        self.protocol("WM_DELETE_WINDOW", self.close)

        # หัว
        head = Box(self, bg=CARD)
        head.pack(fill="x")
        hi = Box(head, bg=CARD)
        hi.pack(fill="x", padx=S(24), pady=S(14))
        L(hi, T("ผลการแยกเสียง"), 12, "bold", bg=CARD, anchor="w").pack(fill="x")
        L(hi, base, 17, "bold", color=TEXT, bg=CARD, anchor="w", justify="left", wraplength=S(820)).pack(
            fill="x", pady=(S(2), 0))
        Rule(self, LINE2).pack(fill="x")

        # ท้าย: ปุ่ม
        foot = Box(self, bg=CARD)
        foot.pack(side="bottom", fill="x")
        Rule(foot, LINE2).pack(fill="x")
        fi = Box(foot, bg=CARD)
        fi.pack(fill="x", padx=S(24), pady=S(12))
        ctk.CTkButton(fi, text=T("ปิด"), width=90, height=42, corner_radius=21, fg_color=LINE, hover_color=LINE2,
                      text_color=TEXT, font=F(14), command=self.close).pack(side="right")
        self.save_btn = ctk.CTkButton(
            fi, text=T("บันทึกไฟล์ที่เลือก"), width=180, height=42, corner_radius=21, fg_color=ACCENT,
            hover_color=ACCENT_HOVER, text_color=ON_ACCENT, text_color_disabled=ON_ACCENT, font=F(14, "bold"),
            command=self.save)
        self.save_btn.pack(side="right", padx=(0, S(8)))
        self.msg = L(fi, T("ยังไม่ได้บันทึก"), 12, bg=CARD, anchor="w")
        self.msg.pack(side="left", fill="x", expand=True)

        # เนื้อหาเลื่อนได้ (ลากขยายส่วนฟังเทียบจนเกินหน้าต่างก็ยังเลื่อนลงไปถึงส่วนบันทึก)
        self.body_scroll = ScrollList(self, 100, page=True)
        self.body_scroll.pack(fill="both", expand=True)
        body = Box(self.body_scroll.inner)
        body.pack(fill="both", expand=True, padx=S(24), pady=(S(16), S(4)))

        # ===== การ์ด 1: ฟัง =====
        hd, c1 = self.card(body, T("ฟังเทียบ"))
        self.c1 = c1
        self.sel = (0.0, self.total)  # ช่วงที่เลือก (วินาที)
        self.time_lbl = L(hd, "", 12, bg=CARD, anchor="e")
        self.time_lbl.pack(side="right")
        self.video = None
        if video:
            vw = S(min(max(app.pv_w, 200), 1600))
            self.video = VideoView(c1, app.ffmpeg or "ffmpeg", video, vw, round(vw * 9 / 16))
            self.video.pack(side="left", anchor="n")
            # ตัวคั่นซ้าย/ขวา: ลากเพื่อขยายภาพ (คลื่นเสียงแคบลง)
            vs = tk.Frame(c1, bg=CARD, width=S(18), cursor="sb_h_double_arrow")
            vs.pack(side="left", fill="y", padx=(S(2), S(8)))
            grip = tk.Frame(vs, bg=LINE2, width=S(4), height=S(40), cursor="sb_h_double_arrow")
            grip.place(relx=0.5, rely=0.5, anchor="center")
            for w in (vs, grip):
                w.bind("<Button-1>", self.vs_press)
                w.bind("<B1-Motion>", self.vs_drag)
                w.bind("<ButtonRelease-1>", self.vs_release)
                w.bind("<Enter>", lambda _e, g=grip: g.configure(bg=ACCENT))
                w.bind("<Leave>", lambda _e, g=grip: g.configure(bg=LINE2))
        else:  # ไม่มีภาพ: ปุ่มเล่นอยู่ซ้าย ปุ่มเล่นจากต้นช่วงอยู่ใต้
            left = Box(c1, bg=CARD)
            left.pack(side="left", anchor="n", padx=(0, S(16)))
        right = self.right = Box(c1, bg=CARD)
        right.pack(side="left", fill="x", expand=True)
        ctl = Box(right, bg=CARD)
        ctl.pack(fill="x")
        self.restart_btn = tk.Canvas(ctl if video else left, width=S(40), height=S(40), bg=CARD, bd=0, highlightthickness=0,
                                     cursor="hand2")
        self.play_btn = tk.Canvas(ctl if video else left, width=S(56), height=S(56), bg=CARD, bd=0,
                                  highlightthickness=0, cursor="hand2")
        if video:
            self.restart_btn.pack(side="left", padx=(0, S(10)))
            self.play_btn.pack(side="left", padx=(0, S(16)))
        else:
            self.play_btn.pack()
            self.restart_btn.pack(pady=(S(10), 0))
        self.restart_btn.bind("<Button-1>", lambda _e: self.restart())
        self.restart_btn.bind("<Enter>", lambda _e: self.draw_restart(True))
        self.restart_btn.bind("<Leave>", lambda _e: self.draw_restart(False))
        self.draw_restart(False)
        self.play_btn.bind("<Button-1>", lambda _e: self.toggle())
        self.play_btn.bind("<Enter>", lambda _e: self.draw_play(True))
        self.play_btn.bind("<Leave>", lambda _e: self.draw_play(False))
        self.draw_play()
        self.hear = L(ctl, "", 15, "bold", color=TEXT, bg=CARD, anchor="w")
        self.hear.pack(side="left", fill="x", expand=True)
        box = tk.Frame(right, bg=BG, bd=0, highlightthickness=1, highlightbackground=LINE2, highlightcolor=LINE2)
        box.pack(fill="x", pady=(S(6), 0))
        layers = [(k, peaks[k], self.color[k]) for k in reversed(self.KEYS)]  # ดนตรีอยู่ล่างสุด เสียงร้องบนสุด
        self.wave = MixWave(box, layers, self.jump, on_select=self.on_select,
                            min_gap=min(0.5 / self.total, 0.5), height=app.pv_wave or (100 if video else 84),
                            bg=BG)
        self.wave.pack(fill="x", padx=S(8), pady=(S(8), S(2)))
        Rule(box, LINE).pack(fill="x", padx=S(8))
        self.ruler = tk.Canvas(box, height=S(18), bg=BG, bd=0, highlightthickness=0)
        self.ruler.pack(fill="x", padx=S(8), pady=(0, S(4)))
        self.ruler.bind("<Configure>", lambda _e: self.draw_ruler())
        srow = Box(right, bg=CARD)
        srow.configure(height=S(26))  # สูงคงที่: ปุ่ม "เลือกทั้งหมด" โผล่มาแล้วหน้าต่างไม่ยืด
        srow.pack(fill="x", pady=(S(6), 0))
        srow.pack_propagate(False)
        self.sel_lbl = L(srow, "", 12, color=TEXT, bg=CARD, anchor="w")
        self.sel_lbl.pack(side="left", fill="y")
        self.sel_reset = ctk.CTkButton(srow, text=T("เลือกทั้งหมด"), width=10, height=24, corner_radius=12,
                                       font=F(11), fg_color=LINE, hover_color=LINE2, text_color=TEXT, bg_color=CARD,
                                       command=lambda: self.set_sel(0.0, self.total))
        self.sel_hint = L(srow, T("ลากที่จับใต้คลื่นเสียงเพื่อเลือกช่วง"), 11, bg=CARD, anchor="e")
        self.sel_hint.pack(side="right")
        srow.bind("<Configure>", lambda _e: self.fit_hint())
        self.srow = srow
        self.show_sel()
        # ตัวคั่นบน/ล่าง ใต้ส่วนฟังเทียบ: ลากลง = คลื่นเสียงสูงขึ้น
        hd.master.pack_configure(pady=0)
        hs = tk.Frame(body, bg=BG, height=S(18), cursor="sb_v_double_arrow")
        hs.pack(fill="x", pady=(0, S(2)))
        hgrip = tk.Frame(hs, bg=LINE2, width=S(44), height=S(4), cursor="sb_v_double_arrow")
        hgrip.place(relx=0.5, rely=0.5, anchor="center")
        for w in (hs, hgrip):
            w.bind("<Button-1>", self.hs_press)
            w.bind("<B1-Motion>", self.hs_drag)
            w.bind("<ButtonRelease-1>", lambda _e: self.app.save_cfg())
            w.bind("<Enter>", lambda _e: hgrip.configure(bg=ACCENT))
            w.bind("<Leave>", lambda _e: hgrip.configure(bg=LINE2))

        # ===== การ์ด 2: ปรับเสียง =====
        hd, c2 = self.card(body, T("ปรับเสียง"))
        self.master_pct = L(hd, "", 12, bg=CARD, width=5, anchor="e")
        self.master_pct.pack(side="right")
        self.mwedge = StepWedge(hd, self.mvol, ACCENT, self.set_master, w=120, h=24, n=10, bg=CARD)
        self.mwedge.pack(side="right", padx=(S(6), 0))
        self.spk = tk.Canvas(hd, width=S(24), height=S(20), bg=CARD, bd=0, highlightthickness=0, cursor="hand2")
        self.spk.pack(side="right")
        self.spk.bind("<Button-1>", lambda _e: self.mute_all())
        L(hd, T("เสียงรวม"), 12, bg=CARD).pack(side="right", padx=(0, S(8)))

        chans = Box(c2, bg=CARD)
        chans.pack(fill="x")
        nk = len(self.KEYS)
        chans.grid_columnconfigure(tuple(range(0, nk * 2, 2)), weight=1, uniform="c")
        for i in range(1, nk):
            Rule(chans, LINE, vertical=True).grid(row=0, column=i * 2 - 1, sticky="ns", padx=S(16))
        self.wedges, self.pct, self.ms = {}, {}, {}
        for i, k in enumerate(self.KEYS):
            color = self.color[k]
            col = Box(chans, bg=CARD)
            col.grid(row=0, column=i * 2, sticky="nsew")
            top = Box(col, bg=CARD)
            top.pack(fill="x")
            dot = tk.Canvas(top, width=S(12), height=S(12), bg=CARD, bd=0, highlightthickness=0)
            dot.create_oval(1, 1, S(11), S(11), fill=color, outline=color)
            dot.pack(side="left")
            L(top, T(self.NAMES[k]), 14, "bold", color=TEXT, bg=CARD).pack(side="left", padx=(S(8), 0))
            for kind, txt in (("solo", "S"), ("mute", "M")):
                b = ctk.CTkButton(top, text=txt, width=32, height=26, corner_radius=13, font=F(11, "bold"),
                                  border_width=1, border_color=LINE2, fg_color=CARD, hover_color=CARD_SEL,
                                  text_color=MUTED, bg_color=CARD,
                                  command=lambda k=k, kind=kind: self.toggle_ms(k, kind))
                b.pack(side="right", padx=(S(6), 0))
                self.ms[(k, kind)] = b
            row = Box(col, bg=CARD)
            row.pack(fill="x", pady=(S(10), 0))
            self.pct[k] = L(row, "", 22 if nk == 2 else 18, "bold", color=TEXT, bg=CARD, width=5, anchor="e")
            self.pct[k].pack(side="right")
            self.wedges[k] = StepWedge(row, 100, color, lambda v, k=k: self.set_level(k, v),
                                       w=230 if nk == 2 else 150, h=46, n=14 if nk == 2 else 10, bg=CARD)
            self.wedges[k].pack(side="left")
        Rule(c2, LINE).pack(fill="x", pady=S(12))
        pre = Box(c2, bg=CARD)
        pre.pack(fill="x")
        L(pre, T("ปุ่มลัด"), 12, bg=CARD).pack(side="left", padx=(0, S(10)))
        self.chips = []
        for label, lv in self.presets:
            ch = ctk.CTkButton(pre, text=T(label), width=10, height=30, corner_radius=15, font=F(12), border_width=1,
                               border_color=LINE2, fg_color=CARD, hover_color=CARD_SEL, text_color=TEXT,
                               bg_color=CARD, command=lambda lv=lv: self.preset(lv))
            ch.pack(side="left", padx=(0, S(6)))
            self.chips.append((ch, lv))
        # คีย์ / ความเร็ว: ปุ่ม − ค่า + ของแต่ละอย่าง
        Rule(c2, LINE).pack(fill="x", pady=S(12))
        tune = Box(c2, bg=CARD)
        tune.pack(fill="x")
        step = dict(width=30, height=30, corner_radius=15, font=F(15, "bold"), border_width=1, border_color=LINE2,
                    fg_color=CARD, hover_color=CARD_SEL, text_color=TEXT, bg_color=CARD)
        self.tune_val = {}
        for i, (key, label, d) in enumerate((("semi", "คีย์", 1), ("tempo", "ความเร็ว", TEMPO_STEP))):
            L(tune, T(label), 12, bg=CARD).pack(side="left", padx=(S(22) if i else 0, S(10)))
            ctk.CTkButton(tune, text="−", command=lambda k=key, d=d: self.step_tune(k, -d), **step).pack(side="left")
            self.tune_val[key] = L(tune, "", 15, "bold", color=TEXT, bg=CARD, width=5)
            self.tune_val[key].pack(side="left")
            ctk.CTkButton(tune, text="+", command=lambda k=key, d=d: self.step_tune(k, d), **step).pack(side="left")
        self.tune_reset = ctk.CTkButton(tune, text=T("คืนค่าเดิม"), width=10, height=26, corner_radius=13, font=F(11),
                                        fg_color=LINE, hover_color=LINE2, text_color=TEXT, bg_color=CARD,
                                        command=lambda: self.set_tune(0, 100))
        self.tune_msg = L(tune, "", 11, bg=CARD, anchor="e")
        self.tune_msg.pack(side="right")
        self.paint_tune()

        # ===== การ์ด 3: บันทึก =====
        hd, c3 = self.card(body, T("บันทึก"))
        picks = Box(c3, bg=CARD)
        picks.pack(fill="x")
        self.keep = {}
        # เลือกชนิดไฟล์ (ผลแยกเก็บไว้แบบไม่เสียคุณภาพ แปลงตอนบันทึก)
        fseg = ctk.CTkFrame(hd, fg_color=BG, corner_radius=14, border_width=0, bg_color=CARD)
        fseg.pack(side="right")
        self.fmt_btns = {}
        for f in self.formats:
            b = ctk.CTkButton(fseg, text=T("MP4 วิดีโอ") if f == "MP4" else f, width=90 if f == "MP4" else 58,
                              height=26, corner_radius=12, font=F(12, "bold"),
                              command=lambda f=f: self.set_format(f))
            b.pack(side="left", padx=2, pady=2)
            self.fmt_btns[f] = b
        L(hd, T("ชนิดไฟล์"), 12, bg=CARD).pack(side="right", padx=(0, S(8)))
        self.paint_format()
        for key, on in [(k, True) for k in self.KEYS] + [("mix", False)]:
            label = T("แบบที่ปรับไว้") if key == "mix" else T(self.NAMES[key])
            var = tk.BooleanVar(value=on)
            chk = ctk.CTkCheckBox(
                picks, text=label, variable=var, font=F(13), text_color=TEXT, width=10, checkbox_width=20,
                checkbox_height=20, corner_radius=6, border_width=2, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                border_color=LINE2, checkmark_color=ON_ACCENT, bg_color=CARD)
            chk.pack(side="left", padx=(0, S(16)))
            self.keep[key] = (var, chk)
        Rule(c3, LINE).pack(fill="x", pady=S(12))
        loc = Box(c3, bg=CARD)
        loc.pack(fill="x")
        small = dict(width=64, height=30, corner_radius=15, fg_color=LINE, hover_color=LINE2, text_color=TEXT,
                     font=F(12), bg_color=CARD)
        ctk.CTkButton(loc, text=T("เปิด"), command=self.open_folder, **small).pack(side="right", padx=(S(6), 0))
        ctk.CTkButton(loc, text=T("เปลี่ยน"), command=self.pick_folder, **small).pack(side="right")
        L(loc, T("บันทึกที่"), 12, "bold", color=TEXT, bg=CARD).pack(side="left", padx=(0, S(10)))
        self.folder_lbl = L(loc, app.short_path(self.folder, 70), 12, bg=CARD, anchor="w")
        self.folder_lbl.pack(side="left", fill="x", expand=True)

        self.bind("<space>", lambda _e: self.toggle())
        self.fit_wave()
        self.update_idletasks()
        need = (self.winfo_reqheight() - self.body_scroll.winfo_reqheight()
                + self.body_scroll.inner.winfo_reqheight()) / SCALE + 8
        room = self.winfo_screenheight() / SCALE - 80
        h = int(min(max(need, 600), room))
        self.minsize(860 if video else 760, min(h, int(room)))
        self.geometry(f"{980 if video else 880}x{h}")
        self.set_master(self.mvol)
        self.refresh()
        self.after(120, self.tick)
        self.after(100, self.focus_force)
        if self.video:
            self.after(300, lambda: self.video.still(0.0))
            self.after(40, self.vloop)

    # ----- ช่วงที่เลือก -----
    def full_sel(self) -> bool:
        return self.sel[0] <= 0.001 and self.sel[1] >= self.total - 0.001

    def show_sel(self):
        lo, hi = self.sel
        if self.full_sel():
            self.sel_lbl.configure(text=T("ช่วงที่เลือก: ทั้งเพลง ({c})", c=clock_ms(self.total)))
            self.sel_reset.pack_forget()
        else:
            self.sel_lbl.configure(text=T("ช่วงที่เลือก {a} – {b}  ({c})", a=clock_ms(lo), b=clock_ms(hi),
                                          c=clock_ms(hi - lo)))
            if not self.sel_reset.winfo_manager():
                self.sel_reset.pack(side="left", padx=(S(10), 0))
        self.fit_hint()

    def fit_hint(self):
        """ที่แคบ (ขยายภาพไว้กว้าง): ซ่อนคำแนะนำ ไม่ให้ทับช่วงที่เลือก"""
        if not hasattr(self, "srow"):
            return
        need = self.sel_lbl.winfo_reqwidth() + self.sel_hint.winfo_reqwidth() + S(20)
        if self.sel_reset.winfo_manager():
            need += self.sel_reset.winfo_reqwidth() + S(10)
        if self.srow.winfo_width() < need:
            self.sel_hint.pack_forget()
        elif not self.sel_hint.winfo_manager():
            self.sel_hint.pack(side="right")

    def on_select(self, lo: float, hi: float):
        """ลากขอบกรอบ: ตำแหน่งเล่นที่หลุดนอกกรอบกลับมาเริ่มที่ขอบซ้าย"""
        self.sel = (lo * self.total, hi * self.total)
        self.show_sel()
        pos = self.position()
        if not (self.sel[0] <= pos <= self.sel[1]):
            if self.playing:
                self.start(self.sel[0])
            else:
                self.base_pos = self.sel[0]
            self.tick(once=True)

    def set_sel(self, lo: float, hi: float):
        self.wave.set_selection(lo / self.total, hi / self.total)
        self.on_select(lo / self.total, hi / self.total)

    def draw_ruler(self):
        """ขีดบอกเวลาใต้เส้นเสียง (ระยะห่างเลือกให้มีราว 6-10 ขีด)"""
        c = self.ruler
        c.delete("all")
        w = c.winfo_width()
        if w < 10:
            return
        step = next((t for t in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600) if self.total / t <= 10), 1200)
        end = c.create_text(w - 1, S(4), text=clock(self.total), anchor="ne", fill=MUTED, font=TF(10))
        stop = c.bbox(end)[0] - S(6)  # ตัวเลขอื่นต้องไม่ชนเวลาจบ
        last, t = -1e9, 0
        while t <= self.total + 1e-6:
            x = t / self.total * (w - 1)
            c.create_line(x, 0, x, S(4), fill=LINE2)
            tx = c.create_text(x, S(4), text=clock(t), anchor="nw" if t == 0 else "n", fill=MUTED, font=TF(10))
            x0, _y0, x1, _y1 = c.bbox(tx)
            if x0 < last + S(6) or x1 > stop:  # ที่แคบ: ข้ามตัวเลขที่จะทับกัน
                c.delete(tx)
            else:
                last = x1
            t += step
        c.create_line(w - 1, 0, w - 1, S(4), fill=LINE2)

    def card(self, parent, title: str):
        """กรอบมุมมน: หัวข้อเล็ก + เส้นคั่น + เนื้อหา  คืน (แถวหัวข้อ, ที่ใส่เนื้อหา)"""
        f = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=16, border_width=1, border_color=LINE, bg_color=BG)
        f.pack(fill="x", pady=(0, S(12)))
        hd = Box(f, bg=CARD)
        hd.pack(fill="x", padx=S(18), pady=(S(10), S(8)))
        L(hd, title, 13, "bold", color=TEXT, bg=CARD, anchor="w").pack(side="left")
        Rule(f, LINE).pack(fill="x", padx=S(2))
        inner = Box(f, bg=CARD)
        inner.pack(fill="x", padx=S(18), pady=(S(14), S(16)))
        return hd, inner

    def set_format(self, f: str):
        self.fmt = f
        self.app.sep_format = f
        self.app.save_cfg()
        self.paint_format()

    def paint_format(self):
        for f, b in self.fmt_btns.items():
            on = f == self.fmt
            b.configure(fg_color=ACCENT if on else BG, hover_color=ACCENT_HOVER if on else LINE,
                        text_color=ON_ACCENT if on else MUTED)

    def levels_text(self, short: bool = False) -> str:
        """ระดับเสียงที่ได้ยินจริงของทุกส่วน เช่น "เสียงร้อง 25% · ดนตรี 100%" (short = ไว้ใส่ชื่อไฟล์)"""
        if short:
            return " ".join(f"{T(self.SHORT[k])}{round(self.gain(k) * 100)}" for k in self.KEYS)
        return " · ".join(f"{T(self.NAMES[k])} {round(self.gain(k) * 100)}%" for k in self.KEYS)

    def hear_label(self) -> str:
        g = {k: round(self.gain(k) * 100) for k in self.KEYS}
        if len(self.KEYS) == 2:
            return hear_text(g["vocals"], g["music"])
        if all(v < 3 for v in g.values()):
            return T("เงียบ")
        if all(v >= 97 for v in g.values()):
            return T("ต้นฉบับ")
        if g["vocals"] < 3 and g["backing"] >= 97 and g["music"] >= 97:
            return T("คาราโอเกะ")
        return self.levels_text()

    def pick_folder(self):
        d = filedialog.askdirectory(parent=self, initialdir=self.folder)
        if d:
            self.folder = d
            self.app.sep_folder = d
            self.app.save_cfg()
            self.folder_lbl.configure(text=self.app.short_path(d, 70))

    def open_folder(self):
        p = Path(self.folder)
        p.mkdir(parents=True, exist_ok=True)
        os.startfile(p)

    # ----- ความดัง -----
    def gain(self, k: str) -> float:
        if self.muted[k] or (any(self.solo.values()) and not self.solo[k]):
            return 0.0
        return self.level[k] / 100

    def apply_volumes(self):
        for k, ch in self.chans.items():
            ch.set_volume(self.gain(k) * self.mvol / 100)

    def refresh(self):
        for k in self.KEYS:
            self.wedges[k].set(self.level[k], notify=False)
            self.pct[k].configure(text=f"{self.level[k]}%", fg=TEXT if self.gain(k) else MUTED)
            for kind, on_bg, on_fg in (("mute", TEXT, CARD), ("solo", ACCENT, ON_ACCENT)):
                on = (self.muted if kind == "mute" else self.solo)[k]
                b = self.ms[(k, kind)]
                if self.chip_on.get(b) != on:
                    self.chip_on[b] = on
                    b.configure(fg_color=on_bg if on else CARD, text_color=on_fg if on else MUTED,
                                border_color=on_bg if on else LINE2, hover_color=on_bg if on else CARD_SEL)
        plain = not any(self.muted.values()) and not any(self.solo.values())
        for ch, lv in self.chips:
            on = plain and all(self.level[k] == lv[k] for k in self.KEYS)
            if self.chip_on.get(ch) != on:
                self.chip_on[ch] = on
                ch.configure(fg_color=ACCENT if on else CARD, text_color=ON_ACCENT if on else TEXT,
                             border_color=ACCENT if on else LINE2, hover_color=ACCENT_HOVER if on else CARD_SEL)
        self.hear.configure(text=T("ได้ยิน: ") + self.hear_label())
        self.keep["mix"][1].configure(text=T("แบบที่ปรับไว้ ({parts})", parts=self.levels_text()))
        self.wave.set_gains({k: self.gain(k) for k in self.KEYS})
        self.apply_volumes()

    def set_level(self, k: str, v: int):
        self.level[k] = v
        self.refresh()

    def toggle_ms(self, k: str, kind: str):
        d = self.muted if kind == "mute" else self.solo
        d[k] = not d[k]
        self.refresh()

    def preset(self, lv: dict):
        self.level = {k: lv[k] for k in self.KEYS}
        self.muted = {k: False for k in self.KEYS}
        self.solo = {k: False for k in self.KEYS}
        self.refresh()

    def set_master(self, v: int):
        self.mvol = v
        self.mwedge.set(v, notify=False)
        self.master_pct.configure(text=f"{v}%")
        self.draw_speaker(v)
        self.apply_volumes()
        self.app.volume = v
        self.app.save_cfg()

    def mute_all(self):
        if self.mvol:
            self.unmuted = self.mvol
        self.set_master(0 if self.mvol else self.unmuted)

    # ----- คีย์ / ความเร็ว -----
    def step_tune(self, key: str, d: int):
        self.set_tune(self.semi + (d if key == "semi" else 0), self.tempo + (d if key == "tempo" else 0))

    def set_tune(self, semi: int, tempo: int):
        semi = min(max(semi, -SEMI_MAX), SEMI_MAX)
        tempo = min(max(tempo, TEMPO_MIN), TEMPO_MAX)
        if (semi, tempo) == (self.semi, self.tempo):
            return
        self.semi, self.tempo = semi, tempo
        self.tuning = True
        self.paint_tune()
        if self.tune_job:  # กดรัว ๆ: รอให้หยุดกดก่อน ค่อยแปลงเสียงครั้งเดียว
            self.after_cancel(self.tune_job)
        self.tune_job = self.after(350, self.start_tune)

    def paint_tune(self):
        self.tune_val["semi"].configure(text=f"{self.semi:+d}" if self.semi else "0")
        self.tune_val["tempo"].configure(text=f"{self.tempo}%")
        plain = not self.semi and self.tempo == 100
        if plain and self.tune_reset.winfo_manager():
            self.tune_reset.pack_forget()
        elif not plain and not self.tune_reset.winfo_manager():
            self.tune_reset.pack(side="left", padx=(S(14), 0))
        if self.tuning:
            self.tune_msg.configure(text=T("กำลังปรับเสียง…"), fg=ACCENT)
        elif self.tempo != 100:
            self.tune_msg.configure(text=T("ความยาวใหม่ {t}", t=clock(self.total * 100 / self.tempo)), fg=MUTED)
        else:
            self.tune_msg.configure(text="")

    def start_tune(self):
        """แปลงเสียงทุกส่วนตามคีย์/ความเร็วที่ตั้งไว้ในเธรดเบื้องหลัง (ระหว่างนั้นยังฟังเสียงชุดเดิมได้) เสร็จแล้ว tick มารับ"""
        self.tune_job = None
        self.tune_gen += 1
        gen, tempo = self.tune_gen, self.tempo / 100
        af = tune_filter(self.semi, tempo)

        def work():
            try:
                out = load_pcms(self.app.ffmpeg or "ffmpeg", self.files, {k: af for k in self.files})
                if not all(len(a) for a in out.values()):
                    out = None
            except Exception:
                out = None
            self.tune_out.put((gen, out, tempo))

        threading.Thread(target=work, daemon=True).start()

    def take_tune(self):
        """รับเสียงที่แปลงเสร็จ: เปลี่ยนชุดเสียงที่เล่น แล้วเล่นต่อจากตำแหน่งเดิม"""
        while True:
            try:
                gen, out, tempo = self.tune_out.get_nowait()
            except queue.Empty:
                return
            if gen != self.tune_gen:  # มีการปรับใหม่หลังจากนั้น: รอชุดล่าสุด
                continue
            self.tuning = False
            self.paint_tune()
            if out is None:
                self.tune_msg.configure(text=T("ปรับเสียงไม่ได้"), fg=BAD)
                continue
            was, pos = self.playing, self.position()
            if was:
                self.stop()
            self.pcm, self.rate = out, tempo
            if was:
                try:
                    self.start(pos)
                except Exception as e:
                    self.time_lbl.configure(text=T("เล่นไม่ได้: {e}", e=e), fg=BAD)
                self.draw_play()

    def draw_speaker(self, v: int):
        c, k = self.spk, SCALE
        c.delete("all")
        col = TEXT if v else MUTED
        c.create_polygon(2 * k, 7 * k, 6 * k, 7 * k, 11 * k, 2 * k, 11 * k, 18 * k, 6 * k, 13 * k, 2 * k, 13 * k,
                         fill=col, outline=col)
        if not v:
            c.create_line(15 * k, 7 * k, 21 * k, 13 * k, fill=col, width=2 * k, capstyle="round")
            c.create_line(21 * k, 7 * k, 15 * k, 13 * k, fill=col, width=2 * k, capstyle="round")
            return
        for r, on in ((7, v > 0), (11, v > 50)):
            if on:
                c.create_arc((7 - r) * k, (10 - r) * k, (7 + r) * k, (10 + r) * k, start=-45, extent=90,
                             style="arc", outline=col, width=2 * k)

    def draw_restart(self, hover: bool):
        """ปุ่มเล่นจากต้นช่วง (ต้นกรอบที่เลือก)"""
        c, z = self.restart_btn, S(40)
        c.delete("all")
        c.create_oval(1, 1, z - 1, z - 1, fill=CARD_SEL if hover else CARD, outline=LINE2, width=1)
        m, k = z / 2, z / 40
        c.create_rectangle(m - 8 * k, m - 7 * k, m - 5 * k, m + 7 * k, fill=ACCENT, outline="")
        c.create_polygon(m + 8 * k, m - 7 * k, m + 8 * k, m + 7 * k, m - 4 * k, m, fill=ACCENT, outline="")

    # ----- ตัวคั่นปรับขนาด -----
    def fit_wave(self):
        """คลื่นเสียงสูงตามที่ลากไว้ และอย่างน้อยเต็มความสูงของภาพ (ไม่มีช่องว่างใต้คลื่นเสียง)"""
        h = S(self.app.pv_wave or (100 if self.video else 84))
        if self.video:
            self.update_idletasks()
            other = self.right.winfo_reqheight() - (self.wave.wh + self.wave.rail)
            h = max(h, self.video.H - other)
        self.wave.set_height(max(h, S(40)))

    def vs_press(self, e):
        self.vs_start = (e.x_root, self.video.W)

    def vs_drag(self, e):
        x0, w0 = self.vs_start
        most = max(self.c1.winfo_width() - S(26) - S(400), S(200))  # ฝั่งคลื่นเสียงเหลืออย่างน้อย 400
        w = int(min(max(w0 + e.x_root - x0, S(200)), most))
        self.video.set_size(w, round(w * 9 / 16))
        self.fit_wave()

    def vs_release(self, _e):
        self.video.refresh(self.position(), self.playing)
        self.app.pv_w = round(self.video.W / SCALE)
        self.app.save_cfg()

    def hs_press(self, e):
        self.hs_start = (e.y_root, self.wave.wh)

    def hs_drag(self, e):
        y0, h0 = self.hs_start
        h = int(min(max(h0 + e.y_root - y0, S(50)), S(700)))
        self.app.pv_wave = round(h / SCALE)
        self.fit_wave()

    def restart(self):
        try:
            self.start(self.sel[0])
        except Exception as e:
            self.time_lbl.configure(text=T("เล่นไม่ได้: {e}", e=e), fg=BAD)
        self.draw_play()
        self.tick(once=True)

    def vloop(self):
        """ภาพวิดีโอเดินตามเสียง (ถี่กว่า tick ปกติ)"""
        if not self.winfo_exists() or not self.video:
            return
        self.video.update_to(self.position())
        self.after(30, self.vloop)

    def draw_play(self, hover: bool | None = None):
        c, z = self.play_btn, S(56)
        if hover is not None:
            self.play_hover = hover
        c.delete("all")
        c.create_oval(1, 1, z - 1, z - 1, fill=ACCENT_HOVER if getattr(self, "play_hover", False) else ACCENT, outline="")
        m = z / 2
        if getattr(self, "playing", False):
            w, h = z * 0.08, z * 0.15
            for dx in (-z * 0.09, z * 0.09):
                c.create_rectangle(m + dx - w, m - h * 1.4, m + dx + w, m + h * 1.4, fill=ON_ACCENT, outline="")
        else:
            r = z * 0.17
            c.create_polygon(m - r * 0.7, m - r * 1.15, m - r * 0.7, m + r * 1.15, m + r * 1.3, m,
                             fill=ON_ACCENT, outline="")

    # ----- เล่นเสียง: ทั้งสองแทร็กเล่นพร้อมกันคนละช่อง -----
    def position(self) -> float:
        if not self.playing:
            return self.base_pos
        return self.base_pos + (time.monotonic() - self.t0) * self.rate

    def start(self, at: float):
        import numpy as np

        for ch in self.chans.values():
            ch.stop()
        at = min(max(at, 0.0), self.total - 0.05)
        i = int(at / self.rate * self.SR)  # เสียงที่ปรับความเร็วแล้วยาวไม่เท่าเดิม
        sounds = {k: self.pg.sndarray.make_sound(np.ascontiguousarray(self.pcm[k][min(i, len(self.pcm[k]) - 1):]))
                  for k in self.KEYS}
        self.apply_volumes()
        for k in self.KEYS:
            self.chans[k].play(sounds[k])
        self.apply_volumes()
        self.base_pos, self.t0, self.playing = at, time.monotonic(), True
        if self.video:
            self.video.play(at)

    def stop(self):
        self.base_pos = self.position()
        for ch in self.chans.values():
            ch.stop()
        self.playing = False
        if self.video:
            self.video.pause()

    def toggle(self):
        try:
            if self.playing:
                self.stop()
            else:
                lo, hi = self.sel
                self.start(lo if not (lo <= self.base_pos < hi - 0.1) else self.base_pos)
        except Exception as e:
            self.time_lbl.configure(text=T("เล่นไม่ได้: {e}", e=e), fg=BAD)
        self.draw_play()
        self.tick(once=True)

    def jump(self, frac: float):
        at = min(max(frac * self.total, self.sel[0]), self.sel[1])  # คลิกนอกกรอบ = ไปที่ขอบกรอบ
        try:
            if self.playing:
                self.start(at)
            else:
                self.base_pos = at
        except Exception as e:
            self.time_lbl.configure(text=T("เล่นไม่ได้: {e}", e=e), fg=BAD)
        self.tick(once=True)

    def tick(self, once: bool = False):
        if not self.winfo_exists():
            return
        self.take_tune()
        pos = self.position()
        if self.playing and (pos >= self.sel[1] or not any(ch.get_busy() for ch in self.chans.values())):
            self.stop()  # เล่นถึงขอบขวาของกรอบ: หยุด แล้วกลับไปขอบซ้าย
            self.base_pos = pos = self.sel[0]
            self.draw_play()
        self.wave.paint(min(pos / self.total, 1.0))
        self.time_lbl.configure(text=f"{clock(pos)} / {clock(self.total)}", fg=MUTED)
        if self.video and not self.playing:
            self.video.still(pos)
        if self.saving and not self.saving.is_alive():
            self.saving = None
            self.save_done()
        if not once:
            self.after(100, self.tick)

    # ----- บันทึก / ปิด -----
    def save(self):
        picks = [k for k in self.KEYS + ("mix",) if self.keep[k][0].get()]
        if not picks:
            self.msg.configure(text=T("ติ๊กเลือกอย่างน้อย 1 อย่างก่อน"), fg=BAD)
            return
        gains = {k: self.gain(k) for k in self.KEYS}
        if "mix" in picks and not any(gains.values()):
            self.msg.configure(text=T("แบบที่ปรับไว้ตอนนี้เงียบทั้งหมด เพิ่มเสียงก่อนแล้วค่อยบันทึก"), fg=BAD)
            return
        self.save_btn.configure(state="disabled", text=T("กำลังบันทึก…"))
        self.msg.configure(text=T("กำลังบันทึก…"), fg=MUTED)
        self.result: tuple = ()
        cut = None if self.full_sel() else self.sel
        self.saving = threading.Thread(target=self.save_worker, daemon=True,
                                       args=(picks, gains, self.levels_text(True), cut, self.semi, self.tempo))
        self.saving.start()

    def save_worker(self, picks, gains, mix_name, cut=None, semi=0, tempo=100):
        folder = Path(self.folder)
        ext = self.fmt.lower()
        codec = {"mp3": ["-c:a", "libmp3lame", "-b:a", "320k"], "wav": ["-c:a", "pcm_s16le"],
                 "flac": ["-c:a", "flac"], "mp4": ["-c:a", "aac", "-b:a", "256k"]}[ext]
        mp4 = ext == "mp4"
        base = self.base + (f" ({cut_label(cut)})" if cut else "")
        trim = f"atrim=start={cut[0]:.3f}:end={cut[1]:.3f},asetpts=PTS-STARTPTS," if cut else ""
        no_win = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        # ปรับคีย์/ความเร็ว: ตอนบันทึกใช้ตัวปรับคุณภาพสูง (ช้ากว่าตอนฟัง) ถ้า ffmpeg ตัวนี้มี
        tuned = tune_label(semi, tempo)
        tune = tune_filter(semi, tempo / 100, has_rubberband(self.app.ffmpeg or "ffmpeg")) if tuned else ""
        if tuned:
            base += f" ({tuned})"

        def dest(sfx):
            d, n = folder / f"{base}{sfx}.{ext}", 2
            while d.exists():
                d = folder / f"{base}{sfx} ({n}).{ext}"
                n += 1
            return d

        def ffmpeg(args):
            r = subprocess.run([self.app.ffmpeg or "ffmpeg", "-v", "error", "-y"] + args,
                               capture_output=True, creationflags=no_win)
            if r.returncode:
                raise RuntimeError(r.stderr.decode("utf-8", "replace").strip()[-150:])

        # วิดีโอ: ภาพเป็นอินพุตแรก (ตัดช่วง = ต้องเข้ารหัสภาพใหม่ให้ตรงวินาที ไม่ตัด = ใช้ภาพเดิมไม่แปลง)
        v_in = (["-ss", f"{cut[0]:.3f}", "-to", f"{cut[1]:.3f}"] if cut else []) + ["-i", self.video_src or ""]
        x264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
        if tempo != 100:  # ความเร็วเปลี่ยน: ภาพต้องเร็ว/ช้าตามเสียง (เข้ารหัสภาพใหม่)
            x264 = ["-vf", f"setpts=(PTS-STARTPTS)/{tempo / 100:.4f}"] + x264
        recode = bool(cut) or tempo != 100

        def video_out(args, amap, out):
            tail = ["-map", "0:v:0", "-map", amap] + codec + ["-shortest", "-movflags", "+faststart", out]
            try:
                ffmpeg(v_in + args + (x264 if recode else ["-c:v", "copy"]) + tail)
            except RuntimeError:
                if recode:
                    raise
                ffmpeg(v_in + args + x264 + tail)  # ภาพเดิมใส่ MP4 ไม่ได้: แปลงเป็น H.264

        try:
            folder.mkdir(parents=True, exist_ok=True)
            for k in picks:
                if k == "mix":  # ผสมทุกส่วนตามระดับที่ตั้งไว้
                    keys = [x for x in self.KEYS if gains[x] > 0]
                    args, chain = [], ""
                    first = 1 if mp4 else 0  # MP4: อินพุต 0 คือภาพ
                    for i, x in enumerate(keys):
                        args += ["-i", self.files[x]]
                        chain += f"[{i + first}:a]{trim}volume={gains[x]:.3f}[s{i}];"
                    chain += "".join(f"[s{i}]" for i in range(len(keys)))
                    chain += f"amix=inputs={len(keys)}:normalize=0" + (f",{tune}" if tune else "") + "[o]"
                    out = str(dest(T(" (มิกซ์ {parts})", parts=mix_name)))
                    if mp4:
                        video_out(args + ["-filter_complex", chain], "[o]", out)
                    else:
                        ffmpeg(args + ["-filter_complex", chain, "-map", "[o]"] + codec + [out])
                else:  # ผลแยกเป็น WAV: แปลงเป็นชนิดที่เลือก (ตัดเฉพาะช่วงในกรอบถ้ามี)
                    af = ["-af", trim + tune if tune else trim.rstrip(",")] if cut or tune else []
                    out = str(dest(" (" + T(self.NAMES[k]) + ")"))
                    if mp4:
                        video_out(["-i", self.files[k]] + af, "1:a", out)
                    else:
                        ffmpeg(["-i", self.files[k]] + af + codec + [out])
            self.result = (True, picks)
        except Exception as e:
            self.result = (False, str(e))

    def save_done(self):
        ok, val = self.result
        if not ok:
            self.msg.configure(text=T("บันทึกไม่ได้: {e}", e=val), fg=BAD)
            self.save_btn.configure(state="normal", text=T("บันทึกไฟล์ที่เลือก"))
            return
        self.saved = True
        names = ", ".join(T("แบบที่ปรับไว้") if k == "mix" else T(self.NAMES[k]) for k in val)
        self.msg.configure(text=T("✔ บันทึกแล้ว: {names}", names=names), fg=GOOD)
        self.app.set_status(T("✔ บันทึกไฟล์แยกเสียงแล้ว ({names})", names=names), GOOD)
        folder = Path(self.folder)
        self.save_btn.configure(state="normal", text=T("เปิดโฟลเดอร์"), command=lambda: os.startfile(folder))
        if self.app.page_key == "files":
            self.app.refresh_files()

    def close(self):
        if self.saving:
            return
        if not self.saved and not messagebox.askyesno(
                T("ยังไม่ได้บันทึก"), T("ยังไม่ได้บันทึกไฟล์ที่แยกไว้\nปิดเลยไหม? (ผลการแยกจะหายไป)"), parent=self):
            return
        try:
            for ch in self.chans.values():
                ch.stop()
        except Exception:
            pass
        if self.video:
            self.video.close()
        self.pcm = {}
        shutil.rmtree(self.temp_dir, ignore_errors=True)
        if not self.saved:
            self.app.set_status(T("ปิดผลการแยกเสียงแล้ว (ไม่ได้บันทึก)"))
        self.destroy()


# ---------- หน้าต่างหลัก ----------
class App(ctk.CTk, *DND_BASES):
    TABS = ("วิดีโอ", "เสียง", "แยกเสียงร้อง")
    EXTS = {"วิดีโอ": VIDEO_EXTS, "เสียง": AUDIO_EXTS}  # นามสกุลไฟล์ของแต่ละแท็บ
    # ทำเพิ่มหลังแยก (ชื่อตรงกับที่ separate.py รับ)
    EXTRAS = (("karaoke", "แยกเสียงร้องหลักออกจากเสียงประสาน"),)  # ที่เหลือรวมอยู่ในแต่ละโมเดลแล้ว

    def __init__(self, theme: str | None = None):
        cfg = self.load_cfg()
        global LANG
        LANG = cfg.get("lang", "th") if cfg.get("lang") in LANGS else "th"
        self.theme = apply_theme(theme or cfg.get("color", "lavender"))
        ctk.set_appearance_mode("light" if LIGHT else "dark")
        super().__init__(fg_color=BG)
        global SCALE
        SCALE = ctk.ScalingTracker.get_widget_scaling(self)
        self.events: queue.Queue = queue.Queue()
        self.cancel = threading.Event()
        self.busy = False
        self.ffmpeg = find_ffmpeg()
        if self.ffmpeg:  # yt-dlp ตอนตัดช่วงเวลาหา ffmpeg จาก PATH เท่านั้น
            os.environ["PATH"] = str(Path(self.ffmpeg).parent) + os.pathsep + os.environ.get("PATH", "")
        self.info_url = ""
        self.is_playlist = False
        self.pages: dict[str, tk.Frame] = {}
        self.chosen: dict[str, OptionRow] = {}
        self.thumb = None
        self.info_title = ""
        self.rows: list[OptionRow] = []
        self.video_id = ""
        self.dur = 0.0
        self.chapters: list[dict] = []
        self.trim = (0.0, 0.0)
        self.folder = cfg.get("folder", str(DEFAULT_FOLDER))
        self.tab_name = cfg.get("tab", self.TABS[0])
        self.volume = cfg.get("volume", 40)
        self.has_nvidia = bool(shutil.which("nvidia-smi"))  # การ์ดจอ NVIDIA: ชุด AI รุ่น CUDA
        self.gpu_name = GPU_NAME.get()  # การ์ดจอยี่ห้ออื่น ใช้ผ่าน DirectML (โหมดเร็ว + RoFormer แบบ ONNX)
        self.has_gpu = self.has_nvidia or bool(self.gpu_name)
        self.pack_ok = full_ready()  # มีชุด AI เพิ่มแล้วหรือยัง
        self.npu_name = NPU_NAME.get()  # NPU ของ Intel (ไม่มี = "")
        self.device = cfg.get("device", "gpu") if self.has_gpu else "cpu"  # แยกเสียงด้วย gpu / npu / cpu
        if cfg.get("device") == "npu":
            self.device = "npu" if self.npu_name and npu_ready() else ("gpu" if self.has_gpu else "cpu")
        self.pv_w = cfg.get("pv_w", 384) if isinstance(cfg.get("pv_w"), int) else 384  # กว้างภาพในหน้าต่างผล
        self.pv_wave = cfg.get("pv_wave") if isinstance(cfg.get("pv_wave"), int) else None  # สูงคลื่นเสียง
        self.sep_out = cfg.get("sep_out", "audio") if cfg.get("sep_out") in ("audio", "video") else "audio"
        self.vid_opts: list = []  # ความละเอียดที่คลิปมี (ไว้แยกเสียงเป็นวิดีโอ)
        self.vid_h = None
        self.pl_naming = cfg.get("pl_naming", "index") if cfg.get("pl_naming") in ("index", "plain") else "index"
        self.choose = None  # ลิงก์ที่มีทั้งคลิปและเพลย์ลิสต์: รอให้เลือก (ลิงก์, ลิงก์เพลย์ลิสต์, ข้อมูลเพลย์ลิสต์, ลิงก์คลิป)
        self.pl_entries: list = []
        self.pl_sel: set = set()
        self.latest = None  # yt-dlp รุ่นล่าสุดบน PyPI (None = ยังไม่รู้ / ไม่มีเน็ต)
        self.app_latest = None  # Melodrop รุ่นล่าสุดบน GitHub Releases {"version", "url", "size", "page"}
        self.updated = False
        self.checking = False  # กำลังเช็กอัปเดต (กดปุ่มเช็ก)
        self.sep_files: list[str] = []  # ไฟล์ในเครื่องที่เลือกไว้ รอกดแยกเสียง (ตั้งแต่ 2 ไฟล์ = แยกต่อคิวแล้วบันทึกให้เลย)
        self.queue_state: dict[str, str] = {}  # สถานะของไฟล์ในคิว: run / ok / fail (ไม่มี = รอ)
        self.job_pct = None  # เปอร์เซ็นต์รวมของงานแยกเสียงที่ทำอยู่ (None = ไม่ได้แยกเสียงอยู่)
        self.check_state = ""  # "" ยังไม่ได้กดเช็ก / "ok" เช็กแล้ว / "fail" เช็กไม่ได้
        self.extras = [x for x in cfg.get("extras", []) if x in dict(self.EXTRAS)]  # ทำเพิ่มหลังแยก
        self.sep_level = cfg.get("sep_level", "normal") if cfg.get("sep_level") in dict(SEP_LEVELS) else "normal"
        self.sep_format = cfg.get("sep_format", "MP3")  # ชนิดไฟล์ตอนบันทึกผลแยกเสียง
        self.batch_fmt = cfg.get("batch_fmt") if cfg.get("batch_fmt") in Player.FORMATS else \
            (self.sep_format if self.sep_format in Player.FORMATS else "MP3")  # ชนิดไฟล์ของผลที่แยกต่อคิว
        self.sep_folder = cfg.get("sep_folder", self.folder)  # ที่บันทึกผลแยกเสียง (ตั้งในหน้าต่างผลการแยกเสียง)
        self.mode = cfg.get("mode", "download")
        if self.mode not in ("download", "separate"):
            self.mode = "download"
        self.dl_tab = self.tab_name if self.tab_name in self.TABS[:2] else self.TABS[0]
        # นามสกุลไฟล์ที่เลือกไว้ของแท็บ วิดีโอ/เสียง: เปิดโปรแกรมทุกครั้งเริ่มที่ MP4 / MP3 (ไม่จำข้ามรอบ)
        self.exts = {tab: self.EXTS[tab][0] for tab in self.TABS[:2]}
        self.item_state: dict[int, str] = {}  # คลิปในเพลย์ลิสต์ที่โหลดรอบล่าสุด: run กำลังโหลด / ok เสร็จ / fail โหลดไม่ได้
        self.dl_prog = ""  # ข้อความบนปุ่มดาวน์โหลดระหว่างโหลด "90% 5/10" = เปอร์เซ็นต์ของคลิปนี้ (กลางปุ่ม) + ลำดับคลิป/ทั้งหมด (ตัวเล็กชิดขวา)
        self.page_key = ""
        self.trim_ok = False
        self.cfg_model = cfg.get("model")
        self.last_info = None
        self.info_time = 0.0  # เวลาที่อ่านข้อมูลลิงก์ล่าสุด (ข้อมูลยังใหม่ = ใช้โหลดได้เลย ไม่ต้องอ่านซ้ำ)
        self.thumb_img = None
        self.palette = None
        self.shell_size = None  # ขนาดที่จัดหน้าตาไว้ล่าสุด
        self.size_job = None

        self.title("Melodrop")
        if ICON_FILE.exists():
            self.iconbitmap(str(ICON_FILE))
        self.geometry("860x880")
        self.minsize(640, 440)
        self.no_full_repaint()
        self.build_ui()
        self.bind("<Configure>", self.on_root_size, add="+")
        if not self.ffmpeg:
            self.set_status(T("⚠ ไม่พบ ffmpeg: แปลง MP3 และรวมไฟล์ความชัดสูงจะทำไม่ได้ ให้รัน setup.bat"), BAD)
        self.setup_drop()
        self.after(100, self.pump)
        self.after(200, lambda: self.entry.focus_set())
        self.start_check(False)

    def build_ui(self):
        """สร้างหน้าตาทั้งหมด (เรียกซ้ำตอนเปลี่ยนธีม)"""
        R = RADIUS
        self.pages, self.chosen, self.rows = {}, {}, []
        self.naming_btns = []

        # ทุกอย่างอยู่ในกรอบนี้ ขนาดกรอบตามหน้าต่าง แต่ระหว่างลากย่อ/ขยายยังไม่เปลี่ยน (ดู on_root_size)
        shell = self.shell = Box(self)
        if self.shell_size:
            shell.place(x=0, y=0, width=self.shell_size[0], height=self.shell_size[1])
        else:
            shell.place(x=0, y=0, relwidth=1, relheight=1)

        # แถบสถานะล่างสุด (pack ก่อน ไม่ให้โดนเบียดตกขอบ)
        sbar = Box(shell, bg=RAIL)
        sbar.pack(side="bottom", fill="x")
        Rule(sbar, LINE2).pack(fill="x")
        self.sys_lbl = L(sbar, self.system_text(), 11, bg=RAIL)
        self.sys_lbl.pack(side="right", padx=S(14), pady=S(5))
        self.status = L(sbar, T("พร้อม"), 12, bg=RAIL, anchor="w")
        self.status.pack(side="left", fill="x", expand=True, padx=S(14), pady=S(5))

        body = Box(shell)
        body.pack(fill="both", expand=True)

        # แถบเมนูข้าง
        rail = Box(body, bg=RAIL)
        rail.configure(width=S(92))
        rail.pack(side="left", fill="y")
        rail.pack_propagate(False)
        Rule(body, LINE2, vertical=True).pack(side="left", fill="y")
        L(rail, ICON, 22, "bold", color=ACCENT, bg=RAIL).pack(pady=(S(18), S(14)))
        self.rail_items: dict[str, RailItem] = {}
        for key, icon, text in (("download", "\u2b07", T("ดาวน์โหลด")), ("separate", "\u266b", T("แยกเสียง")),
                                ("files", "\U0001f5c0", T("ไฟล์ของฉัน")), ("settings", "\u2699", T("ตั้งค่า"))):
            item = RailItem(rail, icon, text, lambda k=key: self.set_mode(k))
            item.pack(side="bottom" if key == "settings" else "top", fill="x", padx=S(8),
                      pady=(S(3), S(12)) if key == "settings" else S(3))
            self.rail_items[key] = item

        main = Box(body)
        main.pack(side="left", fill="both", expand=True)

        # ===== หน้าดาวน์โหลด / แยกเสียง =====
        work = self.work = Box(main)
        top = Box(work, bg=CARD)
        top.pack(fill="x")
        bar = Box(top, bg=CARD)
        bar.pack(fill="x", padx=S(18), pady=S(14))
        self.entry = ctk.CTkEntry(
            bar, height=42, corner_radius=R, border_width=2, border_color=LINE, fg_color=BG,
            text_color=TEXT, placeholder_text_color=MUTED, font=F(14),
            placeholder_text=T("ลิงก์ YouTube"),
        )
        self.entry.pack(side="left", fill="x", expand=True)
        self.clear_btn = ctk.CTkButton(
            bar, text="✕", width=42, height=42, corner_radius=R, fg_color=CARD, hover_color=LINE,
            border_width=2, border_color=LINE, text_color=MUTED, font=F(14), command=self.clear,
        )
        self.clear_btn.pack(side="left", padx=(8, 0))
        self.confirm_btn = ctk.CTkButton(
            bar, text=T("ยืนยัน"), width=104, height=42, corner_radius=R, fg_color=ACCENT, hover_color=ACCENT_HOVER,
            text_color=ON_ACCENT, text_color_disabled=ON_ACCENT, font=F(15, "bold"), command=self.fetch,
        )
        self.confirm_btn.pack(side="left", padx=(8, 0))
        self.palette_dot(bar).pack(side="left", padx=(S(14), 0))
        self.setup_entry_keys()
        Rule(work, LINE2).pack(fill="x")

        # แถบปุ่มล่าง
        act = Box(work, bg=CARD)
        act.pack(side="bottom", fill="x")
        Rule(act, LINE2).pack(fill="x")
        acti = Box(act, bg=CARD)
        acti.pack(fill="x", padx=S(18), pady=(S(10), S(14)))
        frow = self.folder_row = Box(acti, bg=CARD)
        frow.pack(fill="x", pady=(0, S(10)))
        # ปุ่มต้อง pack ก่อนข้อความ ไม่อย่างนั้นที่อยู่ยาว ๆ จะดันปุ่มตกขอบ
        small = dict(width=60, height=28, corner_radius=max(R - 6, 4), fg_color=LINE, hover_color=LINE2,
                     text_color=TEXT, font=F(12))
        ctk.CTkButton(frow, text=T("เปิด"), command=self.open_folder, **small).pack(side="right", padx=(6, 0))
        ctk.CTkButton(frow, text=T("เปลี่ยน"), command=self.pick_folder, **small).pack(side="right")
        L(frow, T("บันทึกที่"), 12, "bold", color=TEXT, bg=CARD).pack(side="left", padx=(0, S(8)))
        self.folder_lbl = L(frow, self.short_path(self.folder), 12, bg=CARD, anchor="w")
        self.folder_lbl.pack(side="left", fill="x", expand=True)
        drow = self.dl_row = Box(acti, bg=CARD)
        drow.pack(fill="x")
        self.dl_btn = ctk.CTkButton(
            drow, text=T("ดาวน์โหลด"), height=48, corner_radius=R + 2 if R < 20 else 24, fg_color=ACCENT,
            hover_color=ACCENT_HOVER, text_color=ON_ACCENT, text_color_disabled=ON_ACCENT, font=F(16, "bold"),
            command=self.main_action, state="disabled",
        )
        # ระหว่างโหลด: ลำดับคลิป/ทั้งหมด ตัวเล็กชิดขอบขวาของปุ่ม (เปอร์เซ็นต์อยู่กลางปุ่ม)
        self.dl_count = L(self.dl_btn, "", 12, "bold", color=blend(ON_ACCENT, ACCENT, 0.25), bg=ACCENT)
        self.dl_btn.pack(side="left", fill="x", expand=True, pady=(0, S(8)))
        self.job_bar = tk.Canvas(drow, height=S(56), bg=CARD, bd=0, highlightthickness=0)
        self.job_bar.bind("<Configure>", lambda _e: self.draw_job_bar())
        self.stop_btn = ctk.CTkButton(
            drow, text=T("หยุด"), width=90, height=48, corner_radius=R + 2 if R < 20 else 24, fg_color=CARD,
            hover_color=LINE, border_width=2, border_color=LINE, text_color=TEXT,
            text_color_disabled=MUTED, font=F(14), command=self.cancel.set, state="disabled",
        )
        self.stop_btn.pack(side="left", padx=(8, 0), pady=(0, S(8)))
        self.bar = ctk.CTkProgressBar(acti, height=6, corner_radius=3, progress_color=ACCENT, fg_color=LINE)
        self.bar.set(0)
        self.bar.pack(fill="x", pady=(S(4), 0))

        self.content_scroll = ScrollList(work, 100, page=True)
        self.content_scroll.pack(fill="both", expand=True)
        content = self.content = self.content_scroll.inner

        # ยังไม่มีลิงก์
        self.sec_empty = Box(content)
        mid = Box(self.sec_empty)
        mid.place(relx=0.5, rely=0.42, anchor="center")
        ring = tk.Canvas(mid, width=S(84), height=S(84), bg=BG, bd=0, highlightthickness=0)
        ring.create_oval(S(2), S(2), S(82), S(82), fill=CARD_SEL, outline=LINE2, width=1)
        ring.create_text(S(42), S(43), text="\u2b07", fill=ACCENT, font=(SYMBOL, -S(34)))
        ring.pack()
        L(mid, T("วางลิงก์ YouTube ในช่องด้านบน"), 16, "bold", color=TEXT).pack(pady=(S(14), S(4)))
        L(mid, T("ได้ทั้งคลิปเดี่ยวและเพลย์ลิสต์"), 12).pack()

        # ลิงก์มีทั้งคลิปและเพลย์ลิสต์: ให้เลือก
        self.sec_choose, cb = self.section(content, T("ลิงก์นี้อยู่ในเพลย์ลิสต์"))
        self.choose_lbl = L(cb, "", 14, "bold", color=TEXT, anchor="w", justify="left", wraplength=S(680))
        self.choose_lbl.pack(fill="x")
        crow = Box(cb)
        crow.pack(fill="x", pady=(S(12), 0))
        big = dict(height=40, corner_radius=20, font=F(14, "bold"))
        ctk.CTkButton(crow, text=T("คลิปนี้คลิปเดียว"), width=170, fg_color=LINE, hover_color=LINE2, text_color=TEXT,
                      command=self.choose_single, **big).pack(side="left")
        ctk.CTkButton(crow, text=T("ทั้งเพลย์ลิสต์"), width=170, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      text_color=ON_ACCENT, command=self.choose_playlist, **big).pack(side="left", padx=(S(10), 0))
        self.naming_seg(crow).pack(side="right")
        L(crow, T("ชื่อไฟล์"), 12).pack(side="right", padx=(0, S(8)))

        # แยกเสียงจากไฟล์ในเครื่อง
        self.sec_local, body_ = self.section(content, T("จากไฟล์ในเครื่อง"))
        drop = ctk.CTkFrame(body_, fg_color=CARD, corner_radius=16, border_width=1, border_color=LINE2,
                            cursor="hand2")
        drop.pack(fill="x")
        self.local_btn = ctk.CTkButton(
            drop, text=T("เลือกไฟล์…"), width=110, height=34, corner_radius=17, fg_color=LINE,
            hover_color=LINE2, text_color=TEXT, font=F(13, "bold"), command=self.separate_local,
        )
        self.local_btn.pack(side="right", padx=S(16))
        self.local_clear = ctk.CTkButton(  # เอาไฟล์ที่เลือกออก
            drop, text="\u2715", width=34, height=34, corner_radius=17, fg_color=CARD, hover_color=LINE,
            text_color=MUTED, font=F(13), command=lambda: self.set_sep_file(None))
        dicon = tk.Label(drop, text="\u266b", font=(SYMBOL, -S(24)), fg=ACCENT, bg=CARD, bd=0, cursor="hand2")
        dicon.pack(side="left", padx=(S(16), S(12)), pady=S(12))
        dtext = Box(drop, bg=CARD)
        dtext.pack(side="left", fill="x", expand=True, pady=S(4))
        b = self.local_lbl = L(dtext, "mp3 · m4a · wav · flac · mp4 · mkv · mov", 12,
                               color=TEXT, bg=CARD, anchor="w", cursor="hand2")
        b.pack(fill="x")
        for w in (drop, dicon, dtext, b):
            w.bind("<Button-1>", lambda _e: self.separate_local())
        # คิว (เลือกไว้ตั้งแต่ 2 ไฟล์): รายการไฟล์ + ชนิดไฟล์และที่บันทึกของผลลัพธ์
        self.queue_box = Box(body_)
        self.queue_list = ScrollList(self.queue_box, height=30)
        self.queue_list.pack(fill="x", pady=(S(8), 0))
        qf = Box(self.queue_box)
        qf.pack(fill="x", pady=(S(8), 0))
        L(qf, T("บันทึกเป็น"), 12).pack(side="left")
        bseg = ctk.CTkFrame(qf, fg_color=CARD, corner_radius=R, border_width=2 if LIGHT else 0, border_color=LINE)
        bseg.pack(side="left", padx=S(8))
        self.bfmt_btns = {}
        for i, f in enumerate(Player.FORMATS):
            fb = ctk.CTkButton(bseg, text=f, width=56, height=26, corner_radius=max(R - 3, 4), font=F(12, "bold"),
                               command=lambda f=f: self.set_batch_fmt(f))
            fb.pack(side="left", padx=(4 if i == 0 else 2, 4 if i == len(Player.FORMATS) - 1 else 2), pady=4)
            self.bfmt_btns[f] = fb
        ctk.CTkButton(qf, text=T("เปลี่ยน"), command=self.pick_sep_folder, **small).pack(side="right")
        self.queue_dir = L(qf, "", 12, anchor="w")
        self.queue_dir.pack(side="left", fill="x", expand=True)
        self.queue_rows: dict = {}
        self.paint_bfmt()

        # ข้อมูลคลิป
        self.sec_clip, body_ = self.section(content)
        self.thumb_lbl = ctk.CTkLabel(body_, text="", width=160, height=90, fg_color=LINE, corner_radius=8)
        self.thumb_lbl.pack(side="left")
        meta = Box(body_)
        meta.pack(side="left", fill="both", expand=True, padx=(S(16), 0))
        self.title_lbl = L(meta, "", 15, "bold", color=TEXT, anchor="w", justify="left", wraplength=S(470))
        self.title_lbl.pack(anchor="w", fill="x", pady=(S(4), 0))
        self.meta_lbl = L(meta, "", 12, anchor="w", justify="left")
        self.meta_lbl.pack(anchor="w", pady=(S(6), 0))

        # ตัดช่วงเวลา (เฉพาะคลิปเดี่ยว)
        self.sec_trim, tbody = self.section(content, T("ช่วงเวลา"))
        top = Box(tbody)
        top.pack(fill="x")
        self.trim_on = tk.BooleanVar(value=False)
        ctk.CTkSwitch(
            top, text=T("ตัดเฉพาะช่วงเวลา"), variable=self.trim_on, command=self.toggle_trim, font=F(13, "bold"),
            text_color=TEXT, fg_color=LINE2, progress_color=ACCENT, button_color=TEXT if LIGHT else "#ffffff",
            button_hover_color=TEXT if LIGHT else "#ffffff", switch_width=44, switch_height=22,
        ).pack(side="left")
        self.chapter_menu = ctk.CTkOptionMenu(
            top, values=["-"], command=self.pick_chapter, width=200, height=30, corner_radius=max(R - 4, 4),
            fg_color=LINE, button_color=LINE, button_hover_color=LINE2, text_color=TEXT, font=F(12),
            dropdown_fg_color=CARD, dropdown_text_color=TEXT, dropdown_hover_color=CARD_SEL, dropdown_font=F(12),
            dynamic_resizing=False,
        )
        self.trim_hint = L(top, "", 12, anchor="w")
        self.trim_hint.pack(side="left", padx=(S(12), 0), fill="x", expand=True)

        self.trim_body = Box(tbody)
        self.slider = RangeSlider(self.trim_body, self.on_slider, bg=BG)
        self.slider.pack(fill="x", pady=(S(6), 0))
        times = Box(self.trim_body)
        times.pack(fill="x", pady=(S(4), S(6)))
        tbox = dict(width=128, height=34, corner_radius=max(R - 6, 4), border_width=2, border_color=LINE,
                    fg_color=CARD, text_color=TEXT, font=F(14, "bold"), justify="center")
        L(times, T("เริ่ม"), 12, "bold", color=TEXT).pack(side="left", padx=(0, S(8)))
        self.start_entry = ctk.CTkEntry(times, **tbox)
        self.start_entry.pack(side="left")
        L(times, T("ถึง"), 12, "bold", color=TEXT).pack(side="left", padx=S(10))
        self.end_entry = ctk.CTkEntry(times, **tbox)
        self.end_entry.pack(side="left")
        for ent in (self.start_entry, self.end_entry):
            self.bind_edit_keys(ent._entry)
            ent._entry.bind("<Return>", lambda _e: (self.apply_times(), "break")[1])
            ent._entry.bind("<FocusOut>", lambda _e: self.apply_times(), add="+")
        for i, ent in enumerate((self.start_entry, self.end_entry)):
            for key, sign in (("<Up>", 1), ("<Down>", -1)):
                ent._entry.bind(key, lambda e, i=i, sign=sign: self.nudge_time(i, sign, e.state))
        ctk.CTkButton(
            times, text=T("▶ ดูช่วงนี้ใน YouTube"), width=150, height=32, corner_radius=max(R - 4, 4), fg_color=LINE,
            hover_color=LINE2, text_color=TEXT, font=F(12), command=self.preview_trim,
        ).pack(side="right")
        L(self.trim_body, T("พิมพ์เวลาแบบ 01:30.250 (นาที:วินาที.มิลลิวินาที) แล้วกด Enter  ·  ลูกศรขึ้น/ลง ขยับ 0.1 วิ "
          "(Shift = 1 วิ, Ctrl = 0.01 วิ)"), 11,
          anchor="w").pack(fill="x")

        # แยกเสียงจากลิงก์: ได้เป็นเสียง หรือวิดีโอ (ภาพจากคลิป + เสียงที่แยก) เลือกความละเอียดได้เท่าที่คลิปมี
        self.sec_vid, vb = self.section(content)
        vrow = Box(vb)
        vrow.pack(fill="x")
        L(vrow, T("ประเภทไฟล์"), 12).pack(side="left", anchor="n", pady=(S(11), 0), padx=(0, S(10)))
        oseg = ctk.CTkFrame(vrow, fg_color=CARD, corner_radius=R, border_width=2 if LIGHT else 0, border_color=LINE)
        oseg.pack(side="left", anchor="n")
        self.out_btns = {}
        for i, (key, label) in enumerate((("audio", "เสียง"), ("video", "วิดีโอ MP4"))):
            b = ctk.CTkButton(oseg, text=T(label), width=70 if key == "audio" else 104, height=30,
                              corner_radius=max(R - 3, 4), font=F(13, "bold"), command=lambda k=key: self.set_sep_out(k))
            b.pack(side="left", padx=(4 if i == 0 else 2, 4 if i == 1 else 2), pady=4)
            self.out_btns[key] = b
        self.res_box = Box(vrow)
        self.res_col = Box(self.res_box)
        self.res_col.pack(side="right")
        L(self.res_box, T("ความละเอียด"), 12).pack(side="right", anchor="n", pady=(S(11), 0), padx=(0, S(10)))
        self.res_holder = Box(self.res_col)
        self.res_holder.pack()
        strip = Box(self.res_col)
        strip.configure(height=S(18), width=S(120))
        strip.pack(pady=(S(2), 0))
        strip.pack_propagate(False)
        self.res_size = L(strip, "", 11)
        strip.bind("<Configure>", lambda _e: self.place_size())  # ปุ่มวางเสร็จ/ขนาดเปลี่ยน: จัดตำแหน่งใหม่
        self.res_btns: dict = {}

        # คลิปในเพลย์ลิสต์: ติ๊กเลือก (ค่าเริ่มต้นเลือกทั้งหมด)
        self.sec_items, ib = self.section(content)
        ih = Box(ib)
        ih.pack(fill="x", pady=(0, S(8)))
        self.items_lbl = L(ih, "", 12, "bold", anchor="w")
        self.items_lbl.pack(side="left")
        self.items_all = L(ih, "", 12, color=ACCENT, cursor="hand2")
        self.items_all.pack(side="left", padx=(S(14), 0))
        self.items_all.bind("<Button-1>", lambda _e: self.toggle_all_items())
        self.naming_seg(ih).pack(side="right")
        L(ih, T("ชื่อไฟล์"), 12).pack(side="right", padx=(0, S(8)))
        self.items_box = ScrollList(ib, height=190)
        self.items_box.pack(fill="x")
        self.item_rows: dict = {}

        # แบบไฟล์ / โมเดล AI
        self.sec_format, fbody = self.section(content, None, rule=False, expand=True)
        fhead = Box(fbody)
        fhead.pack(fill="x", pady=(0, S(8)))
        self.fmt_title = L(fhead, T("แบบไฟล์"), 12, "bold", anchor="w")
        self.fmt_title.pack(side="left")
        self.seg = ctk.CTkFrame(fhead, fg_color=CARD, corner_radius=R, border_width=2 if LIGHT else 0,
                                border_color=LINE)
        self.tab_btns = {}
        for i, name in enumerate(self.TABS[:2]):
            b = ctk.CTkButton(self.seg, text=T(name)[:1].upper() + T(name)[1:], width=120, height=30,
                              corner_radius=max(R - 3, 4), font=F(13, "bold"), command=lambda n=name: self.show_tab(n))
            b.pack(side="left", padx=(4 if i == 0 else 2, 4 if i == 1 else 2), pady=4)
            self.tab_btns[name] = b
        # นามสกุลไฟล์: ปุ่มเล็กใต้ปุ่ม วิดีโอ/เสียง (เปลี่ยนชุดตามแท็บ)
        self.ext_row = Box(fbody)
        self.ext_segs, self.ext_btns = {}, {}
        for tab in self.TABS[:2]:
            seg = ctk.CTkFrame(self.ext_row, fg_color=CARD, corner_radius=max(R - 2, 4), border_width=2 if LIGHT else 0,
                               border_color=LINE)
            exts = self.EXTS[tab]
            for i, e in enumerate(exts):
                b = ctk.CTkButton(seg, text=e.upper(), width=(248 - 4 * (len(exts) + 1)) // len(exts), height=24,
                                  corner_radius=max(R - 5, 4), font=F(11, "bold"),
                                  command=lambda t=tab, e=e: self.set_ext(t, e))
                b.pack(side="left", padx=(4 if i == 0 else 2, 4 if i == len(exts) - 1 else 2), pady=3)
                self.ext_btns[tab, e] = b
            self.ext_segs[tab] = seg
        self.paint_ext()
        self.dev_seg = ctk.CTkFrame(fhead, fg_color=CARD, corner_radius=R, border_width=2 if LIGHT else 0,
                                    border_color=LINE)
        self.dev_btns = {}
        devs = [("gpu", T("การ์ดจอ (GPU)"))] + ([("npu", "NPU")] if self.npu_name and npu_ready() else []) + [("cpu", "CPU")]
        for i, (key, label) in enumerate(devs):
            b = ctk.CTkButton(self.dev_seg, text=label, width=120 if key == "gpu" else 80, height=30,
                              corner_radius=max(R - 3, 4), font=F(13, "bold"),
                              command=lambda k=key: self.set_device(k))
            b.pack(side="left", padx=(4 if i == 0 else 2, 4 if i == len(devs) - 1 else 2), pady=4)
            self.dev_btns[key] = b
        self.dev_lbl = L(fhead, T("ประมวลผลด้วย"), 12)
        self.paint_device()
        # ระดับ: ปกติ (โมเดลตัวเดียว) / ละเอียด (ใช้หลายโมเดลช่วย)
        self.lvl_seg = ctk.CTkFrame(fhead, fg_color=CARD, corner_radius=R, border_width=2 if LIGHT else 0,
                                    border_color=LINE)
        self.lvl_btns = {}
        for i, (key, label) in enumerate(SEP_LEVELS):
            b = ctk.CTkButton(self.lvl_seg, text=T(label), width=90, height=30, corner_radius=max(R - 3, 4),
                              font=F(13, "bold"), command=lambda k=key: self.set_sep_level(k))
            b.pack(side="left", padx=(4 if i == 0 else 2, 4 if i == len(SEP_LEVELS) - 1 else 2), pady=4)
            self.lvl_btns[key] = b
        self.paint_level()
        self.list_box = ScrollList(fbody, height=260)
        self.list_box.pack(fill="both", expand=True)
        # ทำเพิ่มหลังแยก (แสดงเฉพาะหน้าแยกเสียง)
        self.sec_extra = Box(content)
        Rule(self.sec_extra).pack(fill="x")
        ex = Box(self.sec_extra)
        ex.pack(fill="x", padx=S(18), pady=(S(12), S(14)))
        L(ex, T("ส่วนเสริม"), 12, "bold", anchor="w").pack(fill="x", pady=(0, S(6)))
        self.extra_vars = {}
        for key, label in self.EXTRAS:  # ส่วนเสริมที่โหลดแล้ว และเป็นตัวเลือกให้ติ๊ก
            if not self.addon_ok(key):
                continue
            var = tk.BooleanVar(value=key in self.extras)
            ctk.CTkCheckBox(
                ex, text=T(label), variable=var, font=F(13), text_color=TEXT, width=10, checkbox_width=20,
                checkbox_height=20, corner_radius=6, border_width=2, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                border_color=LINE2, checkmark_color=ON_ACCENT, command=self.set_extras,
            ).pack(anchor="w", pady=S(4))
            self.extra_vars[key] = var
        self.addon_rows = {}
        items = [(k, n, d) for k, n, d, _m in ADDONS]
        if self.npu_name:
            items.append(("npu", "ประมวลผลด้วย NPU", T("ใช้ {npu} ช่วยแยกเสียงโหมดเร็ว เร็วกว่า CPU ราว 2-3 เท่า",
                                                         npu=self.npu_name)))
        for key, name, desc in items:  # ส่วนเสริมที่ยังไม่ได้โหลด
            if self.addon_ok(key):
                continue
            row = tk.Frame(ex, bg=CARD, bd=0, highlightthickness=1, highlightbackground=LINE, highlightcolor=LINE)
            row.pack(fill="x", pady=S(4))
            right = Box(row, bg=CARD)
            right.pack(side="right", padx=S(12), pady=S(8))
            btn = ctk.CTkButton(right, text=T("ดาวน์โหลด"), width=104, height=32, corner_radius=16, fg_color=ACCENT,
                                hover_color=ACCENT_HOVER, text_color=ON_ACCENT, text_color_disabled=ON_ACCENT,
                                font=F(13, "bold"), bg_color=CARD, command=lambda k=key: self.start_addon(k))
            btn.pack()
            prog = Box(right, bg=CARD)  # ระหว่างโหลด: หลอด + เปอร์เซ็นต์ + ยกเลิก แทนปุ่ม
            bar = ctk.CTkProgressBar(prog, width=170, height=8, corner_radius=4, progress_color=ACCENT, fg_color=LINE,
                                     bg_color=CARD)
            bar.set(0)
            bar.pack(side="left")
            pct = L(prog, "0%", 12, color=TEXT, bg=CARD, width=5, anchor="e")
            pct.pack(side="left", padx=(S(6), S(8)))
            ctk.CTkButton(prog, text=T("ยกเลิก"), width=70, height=30, corner_radius=15, fg_color=LINE,
                          hover_color=LINE2, text_color=TEXT, font=F(12), bg_color=CARD,
                          command=self.cancel.set).pack(side="left")
            txt = Box(row, bg=CARD)
            txt.pack(side="left", fill="x", expand=True, padx=S(14), pady=S(8))
            L(txt, T(name), 13, "bold", color=TEXT, bg=CARD, anchor="w").pack(fill="x")
            sub = L(txt, T(desc) + "  ·  " + T("ขนาดราว {size}", size=mb_text(self.addon_mb(key))), 11, bg=CARD,
                    anchor="w")
            sub.pack(fill="x")
            self.addon_rows[key] = dict(btn=btn, prog=prog, bar=bar, pct=pct, sub=sub)
        self.has_extra = bool(self.extra_vars or self.addon_rows)

        # โมเดลแยกเสียงสร้างไว้ครั้งเดียว ใช้ได้ทั้งกับไฟล์ในเครื่องและคลิปจากลิงก์
        sep_page = Box(self.list_box.inner)
        sep_page.grid_columnconfigure((0, 1), weight=1, uniform="tile")
        sep_rows = []
        # แสดงเฉพาะโมเดลที่โหลดแล้ว (โมเดลแม่นยำเป็นส่วนเสริม)
        opts = [o for o in options_for_sep(0, self.eff_level()) if o["model"].endswith(".onnx") or self.addon_ok("accurate")]
        for i, o in enumerate(opts):
            row = OptionRow(sep_page, o, self.TABS[2], self.pick)
            row.grid(row=0, column=i, sticky="nsew", padx=(0, S(4)) if i == 0 else (S(4), 0), pady=S(4))
            sep_rows.append(row)
        want = self.cfg_model
        first = next((r for r in sep_rows if r.opt["model"] == want), sep_rows[0])
        first.set_selected(True)
        self.sep_page = sep_page
        self.sep_rows = sep_rows
        self.pages[self.TABS[2]] = sep_page
        self.chosen[self.TABS[2]] = first
        self.after_idle(self.paint_device)

        # ===== ไฟล์ของฉัน =====
        fp = self.files_page = Box(main)
        fhead = Box(fp, bg=CARD)
        fhead.pack(fill="x")
        fh = Box(fhead, bg=CARD)
        fh.pack(fill="x", padx=S(18), pady=S(14))
        self.palette_dot(fh).pack(side="right", padx=(S(14), 0))
        ctk.CTkButton(fh, text=T("รีเฟรช"), command=self.refresh_files, **small).pack(side="right", padx=(6, 0))
        ctk.CTkButton(fh, text=T("เปิดโฟลเดอร์"), command=self.open_folder, **(small | {"width": 96})).pack(side="right")
        L(fh, T("ไฟล์ของฉัน"), 17, "bold", color=TEXT, bg=CARD).pack(side="left")
        self.files_path = L(fh, "", 12, bg=CARD, anchor="w")
        self.files_path.pack(side="left", padx=(S(12), 0), fill="x", expand=True)
        Rule(fp, LINE2).pack(fill="x")
        self.files_list = ScrollList(fp, height=400)
        self.files_list.pack(fill="both", expand=True, padx=(S(18), S(8)), pady=S(10))

        # ===== ตั้งค่า =====
        sp = self.settings_page = Box(main)
        shead = Box(sp, bg=CARD)
        shead.pack(fill="x")
        self.palette_dot(shead).pack(side="right", padx=S(18))
        L(shead, T("ตั้งค่า"), 17, "bold", color=TEXT, bg=CARD).pack(side="left", padx=S(18), pady=S(17))
        Rule(sp, LINE2).pack(fill="x")
        sp_scroll = ScrollList(sp, 100, page=True)
        sp_scroll.pack(fill="both", expand=True)
        sp = sp_scroll.inner
        sec, sb = self.section(sp, T("ที่บันทึกไฟล์"))
        sec.pack(fill="x")
        ctk.CTkButton(sb, text=T("เปิด"), command=self.open_folder, **small).pack(side="right", padx=(6, 0))
        ctk.CTkButton(sb, text=T("เปลี่ยน"), command=self.pick_folder, **small).pack(side="right")
        self.folder_lbl2 = L(sb, self.short_path(self.folder, 80), 13, color=TEXT, anchor="w")
        self.folder_lbl2.pack(side="left", fill="x", expand=True)
        sec, sb = self.section(sp, T("สีธีม"))
        sec.pack(fill="x")
        self.swatches(sb, 34, cols=len(THEMES), bg=BG).pack(side="left")
        sec, sb = self.section(sp, T("ภาษา"))
        sec.pack(fill="x")
        lang_seg = ctk.CTkFrame(sb, fg_color=CARD, corner_radius=R, border_width=2 if LIGHT else 0, border_color=LINE)
        lang_seg.pack(side="left")
        for i, (key, label) in enumerate(LANGS.items()):
            on = key == LANG
            ctk.CTkButton(lang_seg, text=label, width=110, height=30, corner_radius=max(R - 3, 4), font=F(13, "bold"),
                          fg_color=ACCENT if on else CARD, hover_color=ACCENT_HOVER if on else LINE,
                          text_color=ON_ACCENT if on else MUTED, command=lambda k=key: self.change_lang(k),
                          ).pack(side="left", padx=(4 if i == 0 else 2, 4 if i == len(LANGS) - 1 else 2), pady=4)
        sec, sb = self.section(sp, T("ตัวแยกเสียงร้อง (AI)"))
        sec.pack(fill="x")
        self.ai_lbl = L(sb, "", 13, color=TEXT, anchor="w", justify="left")
        self.ai_lbl.pack(side="left", fill="x", expand=True)
        ctk.CTkButton(sb, text=T("โฟลเดอร์โมเดล"), command=self.open_models, **(small | {"width": 110})).pack(side="right")
        sec, sb = self.section(sp, T("เครื่องมือ"), rule=False)
        sec.pack(fill="x")
        self.chk_btn = ctk.CTkButton(sb, text=T("เช็กอัปเดต"), command=lambda: self.start_check(True),
                                     **(small | {"width": 100}))
        self.chk_btn.pack(side="right")
        self.upd_btn = ctk.CTkButton(sb, text=T("อัปเดต"), command=self.do_update,
                                     **(small | {"width": 90, "fg_color": ACCENT, "hover_color": ACCENT_HOVER,
                                                 "text_color": ON_ACCENT}))
        tl = Box(sb)
        tl.pack(side="left", fill="x", expand=True)
        L(tl, f"Melodrop {APP_VERSION}", 13, color=TEXT, anchor="w").pack(fill="x")
        self.upd_lbl = L(tl, "", 12, anchor="w")
        self.upd_lbl.pack(fill="x", pady=(S(4), 0))
        self.paint_update()

        self.build_drop_cover()
        self.paint_local()
        self.set_mode(self.mode)

    def section(self, parent, title: str | None = None, rule: bool = True, expand: bool = False):
        """ส่วนหนึ่งของหน้า: หัวข้อเล็ก + เนื้อหา + เส้นคั่นด้านล่าง  คืน (กรอบนอก, ที่ใส่เนื้อหา)"""
        outer = Box(parent)
        if rule:
            Rule(outer).pack(side="bottom", fill="x")
        inner = Box(outer)
        inner.pack(fill="both", expand=expand, padx=S(18), pady=(S(12), S(14)))
        if title:
            L(inner, title, 12, "bold", anchor="w").pack(fill="x", pady=(0, S(8)))
        body = Box(inner)
        body.pack(fill="both", expand=expand)
        return outer, body

    def system_text(self) -> str:
        if not fast_ready():
            return T("AI แยกเสียง: ยังไม่ติดตั้ง")
        return {"gpu": T("AI แยกเสียง: พร้อม · ใช้การ์ดจอ"), "npu": T("AI แยกเสียง: พร้อม · ใช้ NPU")}.get(
            self.eff_device(), T("AI แยกเสียง: พร้อม · ใช้ CPU"))

    # ---------- เลือกว่าจะแยกเสียงด้วยการ์ดจอหรือ CPU ----------
    def set_device(self, key: str):
        if key == "gpu" and not self.has_gpu:
            return
        self.device = key
        self.paint_device()
        self.save_cfg()
        self.sys_lbl.configure(text=self.system_text())
        if not self.busy:
            self.set_status({"gpu": T("แยกเสียงด้วยการ์ดจอ (เร็ว)"),
                             "npu": T("แยกเสียงด้วย NPU (โหมดเร็ว · โมเดลอื่นใช้การ์ดจอหรือ CPU)")}.get(
                key, T("แยกเสียงด้วย CPU: ช้ากว่าการ์ดจอหลายเท่า")))

    def set_sep_level(self, key: str):
        self.sep_level = key
        self.paint_level()
        for row in self.sep_rows:
            row.set_detail(sep_detail(row.opt, self.eff_level()))
        self.save_cfg()
        self.refresh_action()

    def paint_level(self):
        for key, b in self.lvl_btns.items():
            on = key == self.sep_level
            b.configure(fg_color=ACCENT if on else CARD, hover_color=ACCENT_HOVER if on else LINE,
                        text_color=ON_ACCENT if on else MUTED)

    def fast_selected(self) -> bool:
        """เลือกโมเดลเร็ว (.onnx) อยู่: ตัวเดียวที่รันบน NPU ได้"""
        row = self.chosen.get(self.TABS[2])
        return bool(row) and row.opt.get("model", "").endswith(".onnx")

    def eff_device(self) -> str:
        """ที่ใช้จริง: เลือก NPU ไว้แต่ใช้โมเดลอื่น (NPU ใช้ไม่ได้) = ใช้การ์ดจอแทน (กลับมาเลือกเร็วก็กลับไปใช้ NPU)"""
        if self.device == "npu" and not self.fast_selected():
            return "gpu" if self.has_gpu else "cpu"
        return self.device

    def paint_device(self):
        nb = self.dev_btns.get("npu")
        if nb is not None:  # ปุ่ม NPU ขึ้นเฉพาะตอนเลือกโมเดลเร็ว
            if self.fast_selected() and not nb.winfo_manager():
                nb.pack(side="left", padx=2, pady=4, before=self.dev_btns["cpu"])
            elif not self.fast_selected() and nb.winfo_manager():
                nb.pack_forget()
        for key, b in self.dev_btns.items():
            on = key == self.eff_device()
            off = key == "gpu" and not self.has_gpu
            b.configure(fg_color=ACCENT if on else CARD, hover_color=ACCENT_HOVER if on else LINE,
                        text_color=ON_ACCENT if on else MUTED, text_color_disabled=MUTED,
                        state="disabled" if off else "normal", text=T("การ์ดจอ (ไม่พบ)") if off else b.cget("text"))

    # ---------- สลับหน้าจากแถบข้าง ----------
    def set_mode(self, key: str):
        for k, it in self.rail_items.items():
            it.set_on(k == key)
        page = {"files": self.files_page, "settings": self.settings_page}.get(key, self.work)
        for p in (self.work, self.files_page, self.settings_page):
            if p is not page:
                p.pack_forget()
        if not page.winfo_ismapped():
            page.pack(fill="both", expand=True)
        if key in ("download", "separate") and key != self.page_key:  # เปลี่ยนหน้า: เริ่มที่บนสุด
            self.content_scroll.to_top()
        self.page_key = key
        if key in ("download", "separate"):
            self.mode = key
            self.layout()
            self.show_tab(self.TABS[2] if key == "separate" else self.dl_tab)
            if not self.busy and self.status.cget("text") in [T(h) for h in self.HINTS]:
                self.set_status(self.hint())
        elif key == "files":
            self.refresh_files()
        else:
            using = {"gpu": T("พร้อม · ใช้การ์ดจอ"), "npu": T("พร้อม · ใช้ NPU")}.get(self.eff_device(), T("พร้อม · ใช้ CPU"))
            have = [T(name) for key, name, _d, _m in ADDONS if self.addon_ok(key)]
            extra = T("ส่วนเสริมที่มี: {names}", names=", ".join(have)) if have else \
                T("ยังไม่มีส่วนเสริม โหลดเพิ่มได้ที่หน้าแยกเสียง")
            self.ai_lbl.configure(text=(using if fast_ready() else T("ยังไม่พร้อม")) + "\n" + extra)
        self.save_cfg()

    HINTS = ("พร้อม", "เลือกแบบไฟล์ แล้วกดดาวน์โหลด", "เลือกโมเดล แล้วกดแยกเสียง",
             "ลากไฟล์เพลง/คลิปมาวาง หรือกดเลือกไฟล์ เพื่อแยกเสียงร้อง")

    def hint(self) -> str:
        if self.mode == "separate":
            return T(self.HINTS[2] if self.sep_ready() else self.HINTS[3])
        return T(self.HINTS[1] if self.info_url else self.HINTS[0])

    def set_extras(self):
        self.extras = [k for k, _l in self.EXTRAS if self.extra_vars[k].get()]
        self.save_cfg()
        self.refresh_action()

    def layout(self):
        """จัดส่วนในหน้าดาวน์โหลด/แยกเสียงตามโหมดและว่ามีคลิปแล้วหรือยัง"""
        has = bool(self.info_url)
        sep = self.mode == "separate"
        for sec in (self.sec_empty, self.sec_choose, self.sec_local, self.sec_clip, self.sec_items, self.sec_trim,
                    self.sec_vid, self.sec_format, self.sec_extra):
            sec.pack_forget()
        if sep:
            self.sec_local.pack(fill="x")
        if sep and self.sep_file:  # เลือกไฟล์ในเครื่องไว้: ใช้ไฟล์นั้น ไม่แสดงคลิปจากลิงก์
            has = False
        elif self.choose:  # รอให้เลือกคลิปเดียว/ทั้งเพลย์ลิสต์ ยังไม่แสดงอย่างอื่น
            self.sec_choose.pack(fill="x")
            has = False
        if has:
            self.sec_clip.pack(fill="x")
            if self.is_playlist and not sep:
                self.sec_items.pack(fill="x")
            if self.trim_ok:
                self.sec_trim.pack(fill="x")
            if sep and self.url_sep_ok() and self.vid_opts:
                self.sec_vid.pack(fill="x")
        # หน้าแยกเสียง: รายการโมเดลมีแถวเดียว ไม่ต้องสูง แล้วต่อด้วย "ทำเพิ่มหลังแยก"
        self.list_box.canvas.configure(height=S(122) if sep else S(260))
        if sep:
            self.sec_format.pack(fill="x")
            if self.has_extra:
                self.sec_extra.pack(fill="x")
        elif has:
            self.sec_format.pack(fill="both", expand=True)
        elif not self.choose:
            self.sec_empty.pack(fill="both", expand=True)
        self.fmt_title.configure(text=T("โมเดล AI ที่ใช้แยก") if sep else T("แบบไฟล์"))
        if sep:
            self.seg.pack_forget()
            self.ext_row.pack_forget()
            self.folder_row.pack_forget()
            if not self.dev_seg.winfo_manager():
                self.dev_seg.pack(side="right")
                self.dev_lbl.pack(side="right", padx=(0, S(10)))
                if self.addon_ok("fine"):  # ระดับละเอียดเป็นส่วนเสริม
                    self.lvl_seg.pack(side="left", padx=(S(14), 0))
        else:
            self.dev_seg.pack_forget()
            self.dev_lbl.pack_forget()
            self.lvl_seg.pack_forget()
            self.seg.pack(side="right")
            self.ext_row.pack(fill="x", pady=(0, S(8)), before=self.list_box)
            if not self.folder_row.winfo_manager():
                self.folder_row.pack(fill="x", pady=(0, S(10)), before=self.dl_row)

    def draw_job_bar(self):
        """หลอดแทนปุ่มแยกเสียง: พื้นจาง + ส่วนที่ทำแล้วสีหลัก + ตัวเลขเปอร์เซ็นต์ตรงกลาง"""
        c = self.job_bar
        w, h = c.winfo_width(), c.winfo_height()
        if w < 10 or h < 10:
            return
        from PIL import ImageDraw, ImageFilter, ImageTk

        f = min(max((self.job_pct or 0) / 100, 0.0), 1.0)
        # วาดด้วย PIL ขนาด 2 เท่าแล้วย่อ (ขอบเรียบ) ส่วนที่ทำแล้วมีเงานุ่มด้านล่าง เหมือนลอยขึ้นมา
        k = 2
        W, H = w * k, h * k
        sh = S(7) * k  # ที่ว่างด้านล่างไว้ให้เงา
        x0, x1, y0, y1 = S(2) * k, W - S(2) * k, S(1) * k, H - sh
        bh = y1 - y0
        img = Image.new("RGB", (W, H), CARD)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((x0, y0, x1, y1), radius=bh / 2, fill=LINE)
        fx = x0 + max((x1 - x0) * f, bh)
        if f > 0:
            m = Image.new("L", (W, H), 0)
            ImageDraw.Draw(m).rounded_rectangle((x0, y0 + S(3) * k, fx, y1 + S(3) * k), radius=bh / 2, fill=255)
            m = m.filter(ImageFilter.GaussianBlur(S(4) * k)).point(lambda v: int(v * 0.45))
            img.paste(Image.new("RGB", (W, H), blend(ACCENT, "#000000", 0.35)), (0, 0), m)
            d.rounded_rectangle((x0, y0, fx, y1), radius=bh / 2, fill=ACCENT)
        self.job_img = ImageTk.PhotoImage(img.resize((w, h), Image.LANCZOS))
        c.delete("all")
        c.create_image(0, 0, anchor="nw", image=self.job_img)
        on_fill = fx / k > w / 2 + S(20)  # ตัวเลขอยู่บนส่วนที่ทำแล้ว = สีบนพื้นหลัก
        c.create_text(w / 2, (y0 + y1) / 2 / k, text=f"{self.job_pct or 0}%", fill=ON_ACCENT if on_fill else TEXT,
                      font=TF(16, "bold"))

    def main_action(self):
        if self.mode == "separate":
            if len(self.sep_files) > 1:
                self.separate_batch()
            elif self.sep_file:
                self.separate_file(self.sep_file)
            elif self.url_sep_ok():
                self.download()
        else:
            self.download()

    def url_sep_ok(self) -> bool:
        return bool(self.info_url) and not self.is_playlist

    # ---------- ส่วนเสริม ----------
    def addon_ok(self, key: str) -> bool:
        """ส่วนเสริมนี้โหลดแล้ว: มีชุด AI และไฟล์โมเดลครบ"""
        if key == "npu":
            return npu_ready()
        models = next(m for k, _n, _d, m in ADDONS if k == key)
        return self.pack_ok and all((MODEL_DIR / m).is_file() for m in models)

    def addon_mb(self, key: str) -> float:
        if key == "npu":
            return NPU_MB
        models = next(m for k, _n, _d, m in ADDONS if k == key)
        mb = sum(MODEL_MB[m] for m in models if not (MODEL_DIR / m).is_file())
        return mb + (0 if self.pack_ok else PACK_MB["gpu" if self.has_nvidia else "cpu"])

    def eff_level(self) -> str:
        return self.sep_level if self.addon_ok("fine") else "normal"

    def eff_extras(self) -> list:
        return [x for x in self.extras if self.addon_ok(x)]

    def refresh_action(self):
        running = self.busy and self.job_pct is not None and self.mode == "separate"
        # กำลังแยกเสียง: ปุ่มกลายเป็นหลอดวิ่งซ้ายไปขวา บอกเปอร์เซ็นต์รวมทั้งงาน
        if running and not self.job_bar.winfo_manager():
            self.dl_btn.pack_forget()
            self.job_bar.pack(side="left", fill="x", expand=True, before=self.stop_btn)
        elif not running and self.job_bar.winfo_manager():
            self.job_bar.pack_forget()
            self.dl_btn.pack(side="left", fill="x", expand=True, pady=(0, S(8)), before=self.stop_btn)
        if running:
            self.draw_job_bar()
        if self.mode == "separate":
            n = len(self.sep_files)
            text = T("แยกเสียง {n} ไฟล์", n=n) if n > 1 else T("แยกเสียง")
            ok = self.sep_ready()
        else:
            text, ok = T("ดาวน์โหลด"), bool(self.selected) and not self.choose and not (self.is_playlist and not self.pl_sel)
            if self.busy and self.dl_prog:  # กำลังโหลด: เปอร์เซ็นต์ของคลิปนี้กลางปุ่ม ลำดับคลิป/ทั้งหมดชิดขวา
                text, count = self.dl_prog.split()
                self.dl_count.configure(text=count)
                if not self.dl_count.winfo_manager():
                    self.dl_count.place(relx=1.0, x=-S(22), rely=0.5, anchor="e")
        if not (self.busy and self.dl_prog and self.mode != "separate"):
            self.dl_count.place_forget()
        live = ok  # ยังกดไม่ได้ (ไม่มีลิงก์/ไฟล์) = สีเทา
        self.dl_btn.configure(text=text, state="normal" if ok and not self.busy else "disabled",
                              fg_color=ACCENT if live else LINE2, text_color_disabled=ON_ACCENT if live else MUTED)

    # ---------- ไฟล์ของฉัน ----------
    def refresh_files(self):
        root = Path(self.folder)
        self.files_path.configure(text=self.short_path(self.folder, 70))
        inner = self.files_list.inner
        for w in inner.winfo_children():
            w.destroy()
        found = []
        try:
            for p in [root] + [d for d in root.iterdir() if d.is_dir()]:
                for f in p.iterdir():
                    if f.is_file() and f.suffix.lower() in MEDIA_EXT:
                        st = f.stat()
                        found.append((st.st_mtime, st.st_size, f))
        except OSError:
            pass
        found.sort(key=lambda t: t[0], reverse=True)
        if not found:
            L(inner, T("ยังไม่มีไฟล์ในโฟลเดอร์นี้"), 13).pack(pady=S(40))
            self.files_list.to_top()
            return
        video = {".mp4", ".mkv", ".mov", ".avi", ".wmv", ".flv", ".m4v", ".3gp", ".ts", ".webm"}
        for i, (mt, size, f) in enumerate(found[:300]):
            if i:
                Rule(inner).pack(fill="x")
            row = Box(inner)
            row.pack(fill="x")
            icon = tk.Label(row, text="\u25b6" if f.suffix.lower() in video else "\u266a", font=(SYMBOL, -S(15)),
                            fg=ACCENT, bg=BG, bd=0, width=2)
            icon.pack(side="left", padx=(S(4), S(10)), pady=S(9))
            show = L(row, T("แสดงในโฟลเดอร์"), 12, color=ACCENT, cursor="hand2")
            show.pack(side="right", padx=S(10))
            txt = Box(row)
            txt.pack(side="left", fill="x", expand=True)
            name = f.name if len(f.name) <= 78 else f.name[:60] + " … " + f.name[-14:]
            n = L(txt, name, 13, color=TEXT, anchor="w")
            n.pack(fill="x")
            sub = f"{human_size(size)}  ·  {time.strftime('%d/%m/%Y %H:%M', time.localtime(mt))}"
            if f.parent != root:
                sub += f"  ·  {f.parent.name}"
            m = L(txt, sub, 11, anchor="w")
            m.pack(fill="x")
            parts = (row, icon, txt, n, m, show)

            def hover(on, parts=parts):
                for w in parts:
                    w.configure(bg=CARD_SEL if on else BG)

            for w in parts:
                w.bind("<Enter>", lambda _e, h=hover: h(True))
                w.bind("<Leave>", lambda _e, h=hover: h(False))
            for w in (row, icon, txt, n, m):
                w.bind("<Double-Button-1>", lambda _e, f=f: os.startfile(f))
            show.bind("<Button-1>", lambda _e, f=f: subprocess.Popen(["explorer", "/select,", str(f)]))
        if len(found) > 300:
            L(inner, T("แสดง 300 ไฟล์ล่าสุด จากทั้งหมด {n} ไฟล์", n=len(found)), 11).pack(pady=S(10))
        self.files_list.to_top()

    # ---------- ตั้งค่า ----------
    def open_models(self):
        MODEL_DIR.mkdir(exist_ok=True)
        os.startfile(MODEL_DIR)

    def palette_dot(self, parent):
        """ปุ่มกลมสีของธีมปัจจุบัน กดแล้วเปิดแผงเลือกสี"""
        bg = parent.cget("bg")
        c = tk.Canvas(parent, width=S(30), height=S(30), bg=bg, bd=0, highlightthickness=0, cursor="hand2")
        c.create_oval(S(2), S(2), S(28), S(28), fill=ACCENT, outline=LINE2, width=S(2))
        c.create_arc(S(8), S(8), S(22), S(22), start=-90, extent=180, fill=MUSIC, outline="")
        c.bind("<Button-1>", lambda _e: self.toggle_palette(c))
        return c

    def swatches(self, parent, size: int, cols: int, bg: str):
        """จุดสีของทุกธีม: วงนอกคือพื้น ครึ่งซ้ายคือสีหลัก ครึ่งขวาคือสีดนตรี"""
        f = Box(parent, bg=bg)
        z = S(size)
        for i, (key, t) in enumerate(THEMES.items()):
            c = tk.Canvas(f, width=z, height=z, bg=bg, bd=0, highlightthickness=0, cursor="hand2")
            cur = key == self.theme
            c.create_oval(S(2), S(2), z - S(2), z - S(2), fill=t["BG"], outline=TEXT if cur else t["LINE2"],
                          width=S(3) if cur else S(1))
            r0, r1 = z * 0.27, z * 0.73
            c.create_arc(r0, r0, r1, r1, start=90, extent=180, fill=t["ACCENT"], outline="")
            c.create_arc(r0, r0, r1, r1, start=-90, extent=180, fill=t["MUSIC"], outline="")
            c.grid(row=i // cols, column=i % cols, padx=S(3), pady=S(3))
            c.bind("<Button-1>", lambda _e, k=key: self.change_theme(k))
        return f

    def toggle_palette(self, anchor):
        if self.palette:
            self.close_palette()
            return
        pop = tk.Frame(self, bg=CARD, bd=0, highlightthickness=1, highlightbackground=LINE2)
        self.swatches(pop, 34, cols=4, bg=CARD).pack(padx=S(10), pady=S(10))
        x = anchor.winfo_rootx() - self.winfo_rootx() + anchor.winfo_width()
        y = anchor.winfo_rooty() - self.winfo_rooty() + anchor.winfo_height() + S(8)
        pop.place(x=x, y=y, anchor="ne")
        pop.lift()
        self.palette = (pop, anchor)
        self.bind_all("<Button-1>", self.palette_click)
        self.bind_all("<Escape>", lambda _e: self.close_palette())

    def palette_click(self, e):
        pop, anchor = self.palette or (None, None)
        w = e.widget
        while w is not None and w is not pop and w is not anchor:
            w = getattr(w, "master", None)
        if w is None:
            self.close_palette()

    def close_palette(self):
        if self.palette:
            self.unbind_all("<Button-1>")
            self.unbind_all("<Escape>")
            try:
                self.palette[0].destroy()
            except tk.TclError:
                pass
            self.palette = None

    def change_theme(self, key: str):
        """เปลี่ยนสีทันที: สร้างหน้าตาใหม่ด้วยสีใหม่ แล้วใส่ข้อมูลเดิมกลับ"""
        self.close_palette()
        if key == self.theme:
            return
        if self.busy:
            self.set_status(T("รอให้งานที่ทำอยู่เสร็จก่อน แล้วค่อยเปลี่ยนสี"), BAD)
            return
        self.theme = apply_theme(key)
        ctk.set_appearance_mode("light" if LIGHT else "dark")
        self.configure(fg_color=BG)
        self.rebuild()

    def change_lang(self, key: str):
        """เปลี่ยนภาษาทันที แบบเดียวกับเปลี่ยนสี"""
        global LANG
        if key == LANG or key not in LANGS:
            return
        if self.busy:
            self.set_status(T("รอให้งานที่ทำอยู่เสร็จก่อน แล้วค่อยเปลี่ยนภาษา"), BAD)
            return
        LANG = key
        self.rebuild(keep_status=False)

    def no_full_repaint(self):
        """Windows สั่งวาดทุกปุ่ม/ข้อความในหน้าต่างใหม่หมดทุกครั้งที่ขนาดเปลี่ยนแม้แต่พิกเซลเดียว
        (CS_HREDRAW | CS_VREDRAW ของหน้าต่าง Tk) ตอนลากย่อ/ขยายเลยกระตุก: ปิดไว้ ให้วาดเฉพาะส่วนที่เปลี่ยน"""
        if sys.platform != "win32":
            return
        try:
            u = ctypes.windll.user32
            get = u.GetClassLongPtrW
            get.restype = ctypes.c_ssize_t
            get.argtypes = [ctypes.c_void_p, ctypes.c_int]
            put = u.SetClassLongPtrW
            put.restype = ctypes.c_ssize_t
            put.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
            self.update_idletasks()
            inner = self.winfo_id()
            for hwnd in (u.GetParent(inner), inner):  # TkTopLevel กับ TkChild (ใช้ร่วมทุกหน้าต่างในโปรแกรม)
                if hwnd:
                    put(hwnd, -26, get(hwnd, -26) & ~0x3)  # GCL_STYLE
        except Exception:
            pass

    def on_root_size(self, e):
        """ลากย่อ/ขยายหน้าต่าง: จัดหน้าตาใหม่ครั้งเดียวตอนหยุดลาก
        (จัดใหม่ทุกพิกเซลที่ลาก ปุ่มและข้อความทุกตัวต้องวาดใหม่ทุกครั้ง หน้าต่างเลยกระตุก)"""
        if e.widget is not self:
            return
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 1 or h <= 1 or (w, h) == self.shell_size:
            return
        if self.size_job:
            self.after_cancel(self.size_job)
            self.size_job = None
        old = self.shell_size
        # ครั้งแรก หรือขนาดกระโดดทีเดียว (ขยายเต็มจอ / คืนขนาด): จัดทันที
        if old is None or abs(w - old[0]) > S(150) or abs(h - old[1]) > S(150):
            self.apply_size()
        else:
            self.size_job = self.after(100, self.apply_size)

    def apply_size(self):
        self.size_job = None
        self.shell_size = (self.winfo_width(), self.winfo_height())
        if self.shell.winfo_exists():
            self.shell.place_configure(relwidth=0, relheight=0, width=self.shell_size[0], height=self.shell_size[1])

    def rebuild(self, keep_status: bool = True):
        """สร้างหน้าตาใหม่ทั้งหมด แล้วใส่ข้อมูลเดิม (ลิงก์ คลิป หน้าที่เปิดอยู่) กลับ"""
        row = self.chosen.get(self.TABS[2])
        if row:
            self.cfg_model = row.opt["model"]
        url, page, status = self.entry.get(), self.page_key, self.status.cget("text")
        files = self.sep_files
        for w in list(self.winfo_children()):
            if not isinstance(w, tk.Toplevel):  # หน้าต่างฟังผลแยกเสียงที่เปิดอยู่ปล่อยไว้
                w.destroy()
        self.build_ui()
        if url:
            self.entry.insert(0, url)
        if self.last_info:
            self.show_info(*self.last_info)
            if self.thumb_img is not None:
                self.thumb = ctk.CTkImage(light_image=self.thumb_img, dark_image=self.thumb_img, size=(160, 90))
                self.thumb_lbl.configure(image=self.thumb)
        if files:  # ไฟล์ในเครื่องที่เลือกไว้ (show_info ล้างทิ้ง) ใส่กลับ
            self.sep_files = files
            self.paint_local()
        self.set_mode(page or self.mode)
        if keep_status:
            self.set_status(status)
        self.save_cfg()

    def paint_tabs(self):
        for name, b in self.tab_btns.items():
            on = name == self.tab_name
            b.configure(fg_color=ACCENT if on else CARD, hover_color=ACCENT_HOVER if on else LINE,
                        text_color=ON_ACCENT if on else MUTED)

    @property
    def selected(self) -> OptionRow | None:
        return self.chosen.get(self.tab_name)

    @property
    def sep_file(self) -> str | None:
        """ไฟล์ในเครื่องที่เลือกไว้ (ไฟล์แรกของคิว)  None = ไม่ได้เลือก"""
        return self.sep_files[0] if self.sep_files else None

    # ---------- ตั้งค่า ----------
    def load_cfg(self) -> dict:
        try:
            return json.loads(CONFIG.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def save_cfg(self):
        try:
            row = self.chosen.get(self.TABS[2])
            data = {"folder": self.folder, "tab": self.dl_tab, "color": self.theme, "volume": self.volume,
                    "sep_folder": self.sep_folder, "device": self.device, "lang": LANG, "pl_naming": self.pl_naming,
                    "extras": self.extras, "sep_format": self.sep_format, "sep_level": self.sep_level,
                    "sep_out": self.sep_out, "pv_w": self.pv_w, "pv_wave": self.pv_wave, "batch_fmt": self.batch_fmt,
                    "mode": self.mode, "model": row.opt["model"] if row else ""}
            CONFIG.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    # ---------- ช่องลิงก์ ----------
    def setup_entry_keys(self):
        e = self.entry._entry  # tk.Entry ข้างใน
        self.bind_edit_keys(e)
        e.bind("<Return>", lambda _e: self.fetch())

    def bind_edit_keys(self, e: tk.Entry):
        def on_ctrl(ev):
            # ใช้รหัสปุ่มแทนตัวอักษร เพื่อให้ Ctrl+V/C/X/A ใช้ได้แม้คีย์บอร์ดเป็นภาษาไทย
            code = {86: "<<Paste>>", 67: "<<Copy>>", 88: "<<Cut>>"}.get(ev.keycode)
            if code:
                e.event_generate(code)
                return "break"
            if ev.keycode == 65:
                e.select_range(0, "end")
                e.icursor("end")
                return "break"

        e.bind("<Control-KeyPress>", on_ctrl)

        menu = tk.Menu(self, tearoff=0, font=(FONT, 10))
        menu.add_command(label=T("วาง"), command=lambda: e.event_generate("<<Paste>>"))
        menu.add_command(label=T("คัดลอก"), command=lambda: e.event_generate("<<Copy>>"))
        menu.add_command(label=T("ตัด"), command=lambda: e.event_generate("<<Cut>>"))
        menu.add_separator()
        menu.add_command(label=T("เลือกทั้งหมด"), command=lambda: e.select_range(0, "end"))
        e.bind("<Button-3>", lambda ev: menu.tk_popup(ev.x_root, ev.y_root))

    # ---------- ตัดช่วงเวลา ----------
    def setup_trim(self, info: dict):
        self.video_id = info.get("id") if info.get("extractor_key") == "Youtube" else ""
        self.dur = float(info.get("duration") or 0)
        self.trim_ok = not (self.is_playlist or self.dur < 2)
        self.trim_on.set(False)
        if not self.trim_ok:
            return
        self.trim_body.pack_forget()
        self.chapters = [c for c in info.get("chapters") or [] if c.get("end_time", 0) > c.get("start_time", 0)]
        if len(self.chapters) > 1:
            names = [T("เลือกจากบทในคลิป…")] + [
                f"{clock(c['start_time'])}  {(c.get('title') or '')[:40]}" for c in self.chapters]
            self.chapter_menu.configure(values=names)
            self.chapter_menu.set(names[0])
            self.chapter_menu.pack(side="right", before=self.trim_hint)
        else:
            self.chapter_menu.pack_forget()
        self.set_trim(0.0, self.dur)

    def set_trim(self, lo: float, hi: float):
        self.trim = (lo, hi)
        self.slider.set(self.dur, lo, hi)
        self.show_trim_text()

    def show_trim_text(self, entries: bool = True):
        lo, hi = self.trim
        if entries:
            for ent, v in ((self.start_entry, lo), (self.end_entry, hi)):
                ent.delete(0, "end")
                ent.insert(0, clock_ms(v))
        if self.trim_on.get():
            self.trim_hint.configure(text=T("ได้ไฟล์ยาว {a}  (จากทั้งหมด {b})", a=clock_ms(hi - lo), b=clock(self.dur)), fg=ACCENT)
        else:
            self.trim_hint.configure(text="")
        frac = (hi - lo) / self.dur if self.trim_on.get() and self.dur else 1.0
        for r in self.rows:
            r.set_fraction(frac)
        self.paint_vid()

    def toggle_trim(self):
        if self.trim_on.get():
            self.trim_body.pack(fill="x", padx=S(3), pady=(0, S(4)))
        else:
            self.trim_body.pack_forget()
        self.show_trim_text()

    def on_slider(self, lo: float, hi: float):
        self.trim = (lo, hi)
        self.focus_set()  # ออกจากช่องพิมพ์ ไม่ให้ FocusOut ทับค่าที่ลาก
        self.show_trim_text()

    def apply_times(self):
        lo = parse_clock(self.start_entry.get())
        hi = parse_clock(self.end_entry.get())
        if lo is None or hi is None:
            self.set_status(T("อ่านเวลาไม่ออก พิมพ์แบบ 1:30 หรือ 1:02:30"), BAD)
            self.show_trim_text()
            return
        gap = RangeSlider.MIN_GAP
        lo = min(max(lo, 0.0), max(self.dur - gap, 0.0))
        hi = min(max(hi, lo + gap), self.dur)
        if (lo, hi) != self.trim:
            self.set_trim(lo, hi)
        else:
            self.show_trim_text()

    def nudge_time(self, which: int, sign: int, state: int):
        """ลูกศรขึ้น/ลงในช่องเวลา: ทีละ 0.1 วิ  Shift = 1 วิ  Ctrl = 0.01 วิ"""
        self.apply_times()
        step = 1.0 if state & 0x1 else 0.01 if state & 0x4 else 0.1
        lo, hi = self.trim
        gap = RangeSlider.MIN_GAP
        if which == 0:
            lo = round(min(max(lo + sign * step, 0.0), hi - gap), 3)
        else:
            hi = round(min(max(hi + sign * step, lo + gap), self.dur), 3)
        self.set_trim(lo, hi)
        return "break"

    def pick_chapter(self, label: str):
        names = self.chapter_menu.cget("values")
        i = list(names).index(label) - 1 if label in names else -1
        if i < 0:
            return
        c = self.chapters[i]
        self.trim_on.set(True)
        self.toggle_trim()
        self.set_trim(float(c["start_time"]), min(float(c["end_time"]), self.dur))

    def preview_trim(self):
        import webbrowser

        self.apply_times()
        start = int(self.trim[0])
        if self.video_id:
            webbrowser.open(f"https://www.youtube.com/watch?v={self.video_id}&t={start}s")
        else:
            webbrowser.open(self.info_url)

    def trim_range(self) -> tuple[float, float] | None:
        """ช่วงที่จะตัด หรือ None = โหลดทั้งคลิป"""
        if self.is_playlist or not self.trim_on.get() or not self.dur:
            return None
        lo, hi = self.trim
        if lo <= 0 and hi >= self.dur:
            return None
        return lo, hi

    def clear(self):
        self.entry.delete(0, "end")
        self.entry.focus_set()

    # ---------- อ่านข้อมูลลิงก์ ----------
    def base_opts(self) -> dict:
        o = {
            "quiet": True, "no_warnings": True, "noprogress": True, "windowsfilenames": True,
            "js_runtimes": {"deno": {}, "node": {}},
        }
        if self.ffmpeg:
            o["ffmpeg_location"] = self.ffmpeg
        return o

    def fetch(self):
        url = self.entry.get().strip()
        if self.busy:
            return
        if not url:
            self.set_status(T("ยังไม่มีลิงก์ วางลิงก์ก่อนครับ"), BAD)
            self.entry.focus_set()
            return
        self.set_busy(True, fetching=True)
        self.set_status(T("กำลังอ่านข้อมูลลิงก์…"))
        self.bar.configure(mode="indeterminate")
        self.bar.start()
        if self.page_key not in ("download", "separate"):
            self.set_mode(self.mode)
        self.choose = None
        threading.Thread(target=self.fetch_worker, args=(url,), daemon=True).start()

    @staticmethod
    def split_link(url: str):
        """ลิงก์ YouTube ที่มีทั้ง v= และ list=  คืน (ลิงก์คลิป, ลิงก์เพลย์ลิสต์) ไม่ใช่คืน None"""
        from urllib.parse import parse_qs, urlparse

        u = urlparse(url.strip())
        host = (u.netloc or "").lower()
        if "youtube.com" not in host and "youtu.be" not in host:
            return None
        q = parse_qs(u.query)
        vid = (q.get("v") or [u.path.strip("/") if "youtu.be" in host else ""])[0]
        lst = (q.get("list") or [""])[0]
        if not vid or not lst:
            return None
        return f"https://www.youtube.com/watch?v={vid}", f"https://www.youtube.com/playlist?list={lst}"

    def fetch_worker(self, url: str, ask: bool = True):
        emit = self.events.put
        both = self.split_link(url) if ask else None
        if both:  # ถามก่อนว่าจะเอาคลิปเดียวหรือทั้งเพลย์ลิสต์
            try:
                opts = self.base_opts() | {"extract_flat": "in_playlist"}
                with yt_dlp.YoutubeDL(opts) as ydl:
                    pl = ydl.extract_info(both[1], download=False)
                if pl.get("_type") == "playlist" and len([e for e in pl.get("entries") or [] if e]) > 1:
                    emit(("choose", (url, both[1], pl, both[0])))
                    return
            except Exception:
                pass  # อ่านเพลย์ลิสต์ไม่ได้ (เช่น เพลย์ลิสต์ส่วนตัว) ก็โหลดคลิปเดียวไป
            url = both[0]
        try:
            opts = self.base_opts() | {"extract_flat": "in_playlist", "noplaylist": True}
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
            emit(("info", (url, info)))
        except Exception as e:
            emit(("fetch_error", str(e).replace("ERROR: ", "")))
            return
        self.load_thumb(info)

    def load_thumb(self, info: dict):
        """รูปปก (เพลย์ลิสต์ใช้รูปของคลิปแรกที่ดูได้)"""
        emit = self.events.put
        try:
            thumb = None
            if info.get("_type") == "playlist":
                first = next((e for e in info.get("entries") or [] if e and e.get("id") and e.get("title")), None)
                if first:
                    thumb = f"https://i.ytimg.com/vi/{first['id']}/mqdefault.jpg"
            elif info.get("extractor_key") == "Youtube" and info.get("id"):
                thumb = f"https://i.ytimg.com/vi/{info['id']}/mqdefault.jpg"
            thumb = thumb or info.get("thumbnail") or next(
                (t.get("url") for t in reversed(info.get("thumbnails") or []) if t.get("url")), None)
            if thumb:
                req = urllib.request.Request(thumb, headers={"User-Agent": "Mozilla/5.0"})
                data = urllib.request.urlopen(req, timeout=10).read()
                img = Image.open(io.BytesIO(data)).convert("RGB")
                img.thumbnail((352, 198))
                emit(("thumb", img))
        except Exception:
            pass

    # ---------- เพลย์ลิสต์ ----------
    def choose_single(self):
        """เลือกโหลดคลิปเดียวจากลิงก์ที่มีทั้งคลิปและเพลย์ลิสต์"""
        if not self.choose or self.busy:
            return
        video_url = self.choose[3]
        self.choose = None
        self.set_busy(True, fetching=True)
        self.set_status(T("กำลังอ่านข้อมูลลิงก์…"))
        self.bar.configure(mode="indeterminate")
        self.bar.start()
        threading.Thread(target=self.fetch_worker, args=(video_url, False), daemon=True).start()

    def choose_playlist(self):
        if not self.choose:
            return
        _url, pl_url, pl, _v = self.choose
        self.choose = None
        self.show_info(pl_url, pl)
        threading.Thread(target=self.load_thumb, args=(pl,), daemon=True).start()

    def naming_seg(self, parent):
        """สวิตช์ชื่อไฟล์ของเพลย์ลิสต์: ระบุลำดับ (01 - ชื่อคลิป) / ชื่อเดิม"""
        R = RADIUS
        seg = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=R, border_width=2 if LIGHT else 0, border_color=LINE)
        if not hasattr(self, "naming_btns"):
            self.naming_btns = []
        for i, (key, label) in enumerate((("index", "ระบุลำดับ"), ("plain", "ชื่อเดิม"))):
            b = ctk.CTkButton(seg, text=T(label), width=92, height=28, corner_radius=max(R - 3, 4), font=F(12, "bold"),
                              command=lambda k=key: self.set_naming(k))
            b.pack(side="left", padx=(4 if i == 0 else 2, 4 if i == 1 else 2), pady=4)
            self.naming_btns.append((key, b))
        self.paint_naming()
        return seg

    # ---------- แยกเสียงเป็นวิดีโอ: ประเภทไฟล์ / ความละเอียด ----------
    def build_vid(self, video: list):
        """ความละเอียดที่คลิปมีจริง (ไม่มีตัวที่ใหญ่เกินคลิป) เริ่มที่ตัวชัดสุดไม่เกิน 1080p"""
        opts = []
        for o in video:
            m = re.match(r"(\d+)p", o.get("main", ""))
            if m:
                opts.append(dict(o, h=int(m[1])))
        opts.sort(key=lambda o: o["h"])
        if any(o["h"] >= 360 for o in opts):  # 144p/240p ไม่ต้องมีถ้ามีที่ชัดกว่า
            opts = [o for o in opts if o["h"] >= 360]
        self.vid_opts = opts[-6:]
        fit = [o for o in self.vid_opts if o["h"] <= 1080]
        self.vid_h = (fit[-1] if fit else self.vid_opts[0])["h"] if self.vid_opts else None
        if not hasattr(self, "res_holder"):
            return
        for w in self.res_holder.winfo_children():
            w.destroy()
        self.res_btns = {}
        if not self.vid_opts:
            return
        R = RADIUS
        seg = ctk.CTkFrame(self.res_holder, fg_color=CARD, corner_radius=R, border_width=2 if LIGHT else 0,
                           border_color=LINE)
        seg.pack()
        n = len(self.vid_opts)
        for i, o in enumerate(self.vid_opts):
            b = ctk.CTkButton(seg, text=f"{o['h']}p", width=64, height=30, corner_radius=max(R - 3, 4),
                              font=F(13, "bold"), command=lambda h=o["h"]: self.set_vid_h(h))
            b.pack(side="left", padx=(4 if i == 0 else 2, 4 if i == n - 1 else 2), pady=4)
            self.res_btns[o["h"]] = b
        self.paint_vid()

    def vid_choice(self) -> dict | None:
        if self.sep_out != "video":
            return None
        return next((o for o in self.vid_opts if o["h"] == self.vid_h), None)

    def set_sep_out(self, key: str):
        self.sep_out = key
        self.paint_vid()
        self.save_cfg()

    def set_vid_h(self, h: int):
        self.vid_h = h
        self.paint_vid()

    def paint_vid(self):
        if not hasattr(self, "out_btns"):
            return
        for key, b in self.out_btns.items():
            on = key == self.sep_out
            b.configure(fg_color=ACCENT if on else CARD, hover_color=ACCENT_HOVER if on else LINE,
                        text_color=ON_ACCENT if on else MUTED)
        for h, b in self.res_btns.items():
            on = h == self.vid_h
            b.configure(fg_color=ACCENT if on else CARD, hover_color=ACCENT_HOVER if on else LINE,
                        text_color=ON_ACCENT if on else MUTED)
        if self.sep_out == "video" and self.vid_opts:
            self.res_box.pack(side="right", anchor="n")
        else:
            self.res_box.pack_forget()
        o = next((o for o in self.vid_opts if o["h"] == self.vid_h), None)
        frac = 1.0
        if getattr(self, "trim_on", None) is not None and self.trim_on.get() and self.dur:
            frac = (self.trim[1] - self.trim[0]) / self.dur
        size = (o or {}).get("bytes") or 0
        self.res_size.configure(text=T("ประมาณ {s}", s=human_size(size * frac)) if size else "")
        self.after(30, self.place_size)
        self.after(250, self.place_size)  # เผื่อปุ่มยังวางไม่เสร็จในรอบแรก

    def place_size(self):
        """ขนาดไฟล์อยู่ใต้ปุ่มความละเอียดที่เลือก"""
        b = self.res_btns.get(self.vid_h)
        if not b or not b.winfo_exists() or not self.res_size.winfo_exists():
            return
        strip = self.res_size.master
        want = max(self.res_holder.winfo_reqwidth(), self.res_size.winfo_reqwidth() + S(4))
        if abs(strip.winfo_reqwidth() - want) > 1:
            strip.configure(width=want)  # Configure จะเรียกตัวนี้อีกรอบหลังขนาดเปลี่ยน
            return
        x = b.winfo_rootx() - strip.winfo_rootx() + b.winfo_width() / 2
        half = self.res_size.winfo_reqwidth() / 2
        x = min(max(x, half), max(strip.winfo_width() - half, half))
        self.res_size.place(x=x, y=0, anchor="n")

    def set_naming(self, key: str):
        self.pl_naming = key
        self.paint_naming()
        self.save_cfg()

    def paint_naming(self):
        for key, b in getattr(self, "naming_btns", []):
            if not b.winfo_exists():
                continue
            on = key == self.pl_naming
            b.configure(fg_color=ACCENT if on else CARD, hover_color=ACCENT_HOVER if on else LINE,
                        text_color=ON_ACCENT if on else MUTED)

    def pl_available(self) -> set:
        """ลำดับคลิปที่ดูได้ (คลิปส่วนตัว/ถูกลบไม่มีชื่อ: เริ่มต้นไม่ติ๊ก และติ๊กไม่ได้)"""
        return {i for i, e in enumerate(self.pl_entries, 1) if e.get("title")}

    def build_items(self):
        """รายการคลิปในเพลย์ลิสต์ แต่ละแถวกดเพื่อติ๊ก/เอาติ๊กออก"""
        inner = self.items_box.inner
        for w in inner.winfo_children():
            w.destroy()
        self.item_rows = {}
        self.item_state = {}
        for i, e in enumerate(self.pl_entries, 1):
            row = Box(inner)
            row.pack(fill="x")
            box = tk.Label(row, font=(SYMBOL, -S(16)), bg=BG, bd=0, cursor="hand2", width=2)
            box.pack(side="left", padx=(S(2), S(6)))
            num = L(row, f"{i:02d}", 12, anchor="w", width=3, cursor="hand2")
            num.pack(side="left")
            dur = L(row, human_time(e.get("duration")), 12, anchor="e", cursor="hand2")
            dur.pack(side="right", padx=(S(8), S(6)))
            title = (e.get("title") or T("ดูไม่ได้ (คลิปส่วนตัวหรือถูกลบ)"))[:110]
            name = L(row, title, 13, color=TEXT, anchor="w", cursor="hand2")
            name.pack(side="left", fill="x", expand=True, pady=S(3))
            for w in (row, box, num, dur, name):
                w.bind("<Button-1>", lambda _e, i=i: self.toggle_item(i))
            self.item_rows[i] = (box, name, row, num, dur)
        self.paint_items()
        self.items_box.to_top()

    def paint_items(self):
        ok = self.pl_available()
        for i in self.item_rows:
            self.paint_item(i, i in ok)
        n, total = len(self.pl_sel), len(ok)
        self.items_lbl.configure(text=T("คลิปในเพลย์ลิสต์ · เลือก {n} จาก {total}", n=n, total=total))
        self.items_all.configure(text=T("เอาติ๊กออกทั้งหมด") if n == total else T("เลือกทั้งหมด"))
        self.refresh_action()

    def paint_item(self, i: int, can: bool = True):
        """แถวของคลิป: ติ๊ก/ไม่ติ๊ก  ระหว่างและหลังโหลดมีสีพื้นบอกผล (เขียว = เสร็จ, แดง = โหลดไม่ได้, สีหลัก = กำลังโหลด)"""
        box, name, *rest = self.item_rows[i]
        on = i in self.pl_sel
        dim = MUTED if can else LINE2
        st = self.item_state.get(i)
        if st:
            mark, color, bg = {"ok": ("\u2714", GOOD, blend(BG, GOOD, 0.16)), "fail": ("\u2718", BAD, blend(BG, BAD, 0.14)),
                               "run": ("\u25b6", ACCENT, CARD_SEL)}[st]
            box.configure(text=mark, fg=color)
            name.configure(fg=TEXT)
        else:
            bg = BG
            box.configure(text="\u2611" if on else "\u2610", fg=ACCENT if on else dim)
            name.configure(fg=TEXT if on else dim)
        if box.cget("bg") != bg:
            for w in (box, name, *rest):
                w.configure(bg=bg)

    def toggle_item(self, i: int):
        if self.busy or i not in self.pl_available():
            return
        self.pl_sel ^= {i}
        self.paint_items()

    def toggle_all_items(self):
        if self.busy:
            return
        ok = self.pl_available()
        self.pl_sel = set() if self.pl_sel == ok else set(ok)
        self.paint_items()

    def show_info(self, url: str, info: dict):
        if self.sep_files:
            self.set_sep_file(None)
        self.choose = None
        self.info_url = url
        self.last_info = (url, info)
        self.is_playlist = info.get("_type") == "playlist"
        self.build_vid([])
        if self.is_playlist:
            self.pl_entries = [e for e in info.get("entries") or [] if e]
            count = len(self.pl_entries)
            self.pl_sel = self.pl_available()
            self.build_items()
            video, audio = options_for_playlist(count, *self.exts.values())
            meta = T("เพลย์ลิสต์ · {count} คลิป", count=count) + (f" · {info.get('uploader')}" if info.get("uploader") else "")
        else:
            video, audio = options_for_video(info, *self.exts.values())
            self.build_vid(options_for_video(info)[0])  # แยกเสียงเป็นวิดีโอ: MP4 เสมอ
            parts = [info.get("uploader") or info.get("channel"), human_time(info.get("duration"))]
            if info.get("view_count"):
                parts.append(T("{n} ครั้ง", n=f"{info['view_count']:,}"))
            meta = " · ".join(p for p in parts if p)
        if not video and not audio:
            self.set_status(T("ลิงก์นี้ไม่มีไฟล์ให้โหลด"), BAD)
            return
        self.title_lbl.configure(text=info.get("title") or url)
        self.meta_lbl.configure(text=meta)
        self.thumb_img = None  # ล้างรูปปกเก่าเป็นกรอบว่าง (รอรูปใหม่)
        blank = Image.new("RGB", (32, 18), LINE)
        self.thumb = ctk.CTkImage(light_image=blank, dark_image=blank, size=(160, 90))
        self.thumb_lbl.configure(image=self.thumb, text="")
        self.info_title = info.get("title") or T("เสียง")
        self.build_pages({self.TABS[0]: video, self.TABS[1]: audio})
        self.setup_trim(info)
        if self.page_key not in ("download", "separate"):
            self.set_mode(self.mode)
        self.layout()
        if self.mode == "separate":
            self.show_tab(self.TABS[2])
            self.set_status(T("เลือกโมเดล แล้วกดแยกเสียง") if self.url_sep_ok()
                            else T("เพลย์ลิสต์แยกเสียงไม่ได้ ไปที่ ดาวน์โหลด หรือเลือกไฟล์ในเครื่อง"), MUTED)
        else:
            tab = self.dl_tab if self.chosen.get(self.dl_tab) else (self.TABS[0] if video else self.TABS[1])
            self.show_tab(tab)
            self.set_status(T("เลือกแบบไฟล์ แล้วกดดาวน์โหลด"))

    def build_pages(self, lists: dict[str, list]):
        """สร้างรายการของทุกแท็บไว้ครั้งเดียว สลับแท็บแค่ซ่อน/แสดง"""
        for tab in self.TABS[:2]:
            if tab in self.pages:
                self.pages.pop(tab).destroy()
            self.chosen.pop(tab, None)
        self.rows = []
        for tab, opts in lists.items():
            page = Box(self.list_box.inner)
            self.pages[tab] = page
            if not opts:
                L(page, T("ไม่มีตัวเลือกในหมวดนี้"), 12).pack(pady=S(20))
                continue
            rows = []
            if TILES:
                page.grid_columnconfigure((0, 1), weight=1, uniform="tile")
            for i, o in enumerate(opts):
                row = OptionRow(page, o, tab, self.pick)
                if TILES:
                    row.grid(row=i // 2, column=i % 2, sticky="nsew",
                             padx=(0, S(4)) if i % 2 == 0 else (S(4), 0), pady=S(4))
                else:
                    row.pack(fill="x", pady=S(3))
                rows.append(row)
            self.rows += rows
            default = self.default_row(rows)
            self.chosen[tab] = default
            default.set_selected(True)

    @staticmethod
    def default_row(rows: list[OptionRow]) -> OptionRow:
        """ตัวที่แนะนำ: วิดีโอ 1080p (ถ้าไม่มี เอาตัวแรกที่ไม่เกิน 1080p), เสียง MP3 192 kbps"""
        for r in rows:
            o = r.opt
            if o["kind"] == "sep":
                return r
            if o["kind"] == "audio" and o.get("bitrate") == "192":
                return r
            if o["kind"] == "video" and o["main"] == T("ดีที่สุด"):
                return r
            if o["kind"] == "video" and o["main"].endswith("p") and int(o["main"][:-1]) <= 1080:
                return r
        return rows[0]

    def show_tab(self, name: str):
        self.tab_name = name
        if name in self.TABS[:2]:
            self.dl_tab = name
        self.save_cfg()
        self.paint_tabs()
        if name in self.ext_segs and not self.ext_segs[name].winfo_manager():  # ปุ่มนามสกุลของแท็บนี้
            for w in self.ext_segs.values():
                w.pack_forget()
            self.ext_segs[name].pack(side="right")
        for tab, page in self.pages.items():
            if tab == name:
                page.pack(fill="both", expand=True)
            else:
                page.pack_forget()
        self.list_box.to_top()
        self.refresh_action()

    def set_ext(self, tab: str, ext: str):
        """เปลี่ยนนามสกุลไฟล์ของแท็บ: สร้างรายการใหม่ตามนามสกุลนั้น (วิดีโอ: คงความละเอียดที่เลือกไว้)"""
        if self.busy or self.exts[tab] == ext:
            return
        self.exts[tab] = ext
        self.paint_ext()
        self.save_cfg()
        if not (self.last_info and self.info_url):
            return
        info = self.last_info[1]
        keep = {t: r.opt["main"] for t, r in self.chosen.items() if t == self.TABS[0]}
        if self.is_playlist:
            video, audio = options_for_playlist(len(self.pl_entries), *self.exts.values())
        else:
            video, audio = options_for_video(info, *self.exts.values())
        self.build_pages({self.TABS[0]: video, self.TABS[1]: audio})
        for t, main in keep.items():
            row = next((r for r in self.rows if r.tab == t and r.opt["main"] == main), None)
            if row and row is not self.chosen.get(t):
                self.chosen[t].set_selected(False)
                self.chosen[t] = row
                row.set_selected(True)
        cut = self.trim_range()  # ขนาดไฟล์ของรายการใหม่ตามช่วงที่ตัดไว้
        if cut and self.dur:
            for r in self.rows:
                r.set_fraction((cut[1] - cut[0]) / self.dur)
        self.show_tab(self.tab_name)

    def paint_ext(self):
        for (tab, e), b in self.ext_btns.items():
            on = e == self.exts[tab]
            b.configure(fg_color=ACCENT if on else CARD, hover_color=ACCENT_HOVER if on else LINE,
                        text_color=ON_ACCENT if on else MUTED)

    def pick(self, row: OptionRow):
        if self.busy:
            return
        old = self.chosen.get(row.tab)
        if old is row:
            return
        if old:
            old.set_selected(False)
        self.chosen[row.tab] = row
        row.set_selected(True)
        if row.tab == self.TABS[2]:
            self.save_cfg()
            self.refresh_action()
            self.paint_device()  # ปุ่ม NPU ขึ้น/ซ่อนตามโมเดลที่เลือก
            self.sys_lbl.configure(text=self.system_text())

    # ---------- โฟลเดอร์ ----------
    def pick_folder(self):
        d = filedialog.askdirectory(initialdir=self.folder)
        if d:
            self.folder = d
            self.folder_lbl.configure(text=self.short_path(d))
            self.folder_lbl2.configure(text=self.short_path(d, 80))
            if self.page_key == "files":
                self.refresh_files()
            self.save_cfg()

    @staticmethod
    def short_path(p: str, limit: int = 60) -> str:
        p = str(Path(p))
        home = str(Path.home())
        if p.lower().startswith(home.lower()):
            p = "~" + p[len(home):]
        return p if len(p) <= limit else p[:20] + " … " + p[-(limit - 23):]

    def open_folder(self):
        p = Path(self.folder)
        p.mkdir(parents=True, exist_ok=True)
        os.startfile(p)

    # ---------- ดาวน์โหลด ----------
    def download(self):
        if self.busy or not self.selected:
            return
        if self.selected.opt["kind"] == "sep" and not self.check_ai():
            return
        if self.selected.opt["kind"] == "sep":
            self.job_pct = 0
        folder = Path(self.folder)
        folder.mkdir(parents=True, exist_ok=True)
        self.cancel.clear()
        self.set_busy(True)
        self.bar.set(0)
        if self.item_state:  # ล้างสีผลของรอบก่อน
            self.item_state = {}
            self.paint_items()
        if self.trim_on.get():
            self.apply_times()
        cut = self.trim_range()
        if cut:
            # ffmpeg โหลด+ตัดในคำสั่งเดียว ไม่รายงานเปอร์เซ็นต์ระหว่างทาง และหยุดกลางคันไม่ได้
            self.events.put(("busy", None))
            self.stop_btn.configure(state="disabled")
            self.set_status(T("กำลังโหลดและตัดช่วง {a} – {b}…  (วิดีโอต้องแปลงจุดตัด อาจใช้เวลาสักพัก)", a=clock_ms(cut[0]), b=clock_ms(cut[1])))
        else:
            self.set_status(T("เริ่มดาวน์โหลด…"))
        opt = dict(self.selected.opt)
        vid = self.vid_choice() if opt["kind"] == "sep" else None
        if vid:
            opt["video_format"] = vid["format"]
        # คลิปเดี่ยวที่เพิ่งอ่านข้อมูลมา (ลิงก์ไฟล์ของ YouTube ใช้ได้หลายชั่วโมง): ส่งข้อมูลนั้นไปโหลดเลย
        info = None
        if not self.is_playlist and self.last_info and self.last_info[0] == self.info_url                 and time.monotonic() - self.info_time < 1800:
            info = self.last_info[1]
        threading.Thread(target=self.download_worker, args=(self.info_url, opt, folder, cut, info),
                         daemon=True).start()

    def download_worker(self, url: str, opt: dict, folder: Path, cut: tuple[float, float] | None = None,
                        info: dict | None = None):
        """info = ข้อมูลคลิปที่อ่านไว้แล้วตอนกดยืนยัน: โหลดจากข้อมูลนั้นเลย ไม่ต้องอ่านจาก YouTube ซ้ำ (เริ่มโหลดเร็วขึ้นหลายวินาที)"""
        emit = self.events.put

        # แยกเสียงจากลิงก์: ไฟล์ที่ต้องโหลด (ภาพ+เสียงแยกกัน = 2) ไว้คิดเปอร์เซ็นต์รวม
        parts = {"n": 2 if opt["kind"] == "sep" and "+" in (opt.get("video_format") or "").split("/")[0] else 1,
                 "done": 0}
        cur = {"id": None, "done": 0}  # คลิปที่กำลังโหลด: โหลดไฟล์ย่อย (ภาพ/เสียง) เสร็จไปกี่ไฟล์
        # เพลย์ลิสต์: ผลของแต่ละคลิป ไว้ระบายสีแถวในรายการ (ลำดับในเพลย์ลิสต์ -> run / ok / fail)
        sel = sorted(self.pl_sel) if self.is_playlist else []
        items: dict[int, str] = {}

        def mark(i, state):
            if i in sel and items.get(i) != state:
                items[i] = state
                emit(("item", (i, state)))

        def begin(i):
            """เริ่มทำคลิป i: คลิปก่อนหน้าที่เลือกไว้แต่ยังไม่เสร็จ = โหลดไม่ได้ (yt-dlp ข้ามไปแล้ว)"""
            if not i or items.get(i) == "ok":
                return
            for j in sel:
                if j < i and items.get(j) != "ok":
                    mark(j, "fail")
            mark(i, "run")

        def close_items(stopped: bool):
            """จบงาน: กดหยุด = คลิปที่ค้างกลับเป็นปกติ  ไม่ได้กดหยุด = คลิปที่เลือกแต่ไม่เสร็จคือโหลดไม่ได้"""
            for j in sel:
                if stopped and items.get(j) == "run":
                    mark(j, "")
                elif not stopped and items.get(j) != "ok":
                    mark(j, "fail")

        def hook(d):
            if self.cancel.is_set():
                raise yt_dlp.utils.DownloadCancelled(T("ผู้ใช้กดหยุด"))
            if d["status"] == "finished":
                parts["done"] += 1
            if d["status"] == "downloading" and opt["kind"] == "sep":
                t = d.get("total_bytes") or d.get("total_bytes_estimate")
                if t:
                    f = min((parts["done"] + d.get("downloaded_bytes", 0) / t) / parts["n"], 1.0)
                    emit(("overall", 0.25 * f))
            if d["status"] == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                info = d.get("info_dict") or {}
                begin(info.get("playlist_index"))
                part = T("เสียง") if info.get("vcodec") == "none" else T("ภาพ")
                idx = info.get("playlist_autonumber") or info.get("playlist_index")  # ลำดับในคลิปที่เลือกโหลด
                n = info.get("n_entries") or info.get("playlist_count")
                prefix = T("คลิป {idx}/{n} · ", idx=idx, n=n) if idx and n else ""
                if total:
                    pct = d.get("downloaded_bytes", 0) / total
                    emit(("progress", pct))
                    if opt["kind"] != "sep":  # บนปุ่มดาวน์โหลด: เปอร์เซ็นต์ของคลิปนี้ (ภาพ+เสียงรวมกัน) ลำดับ/ทั้งหมด
                        if info.get("id") != cur["id"]:
                            cur.update(id=info.get("id"), done=0)
                        k = len(info.get("requested_formats") or [0])
                        whole = min((min(cur["done"], k - 1) + pct) / k, 1.0)
                        emit(("button", f"{int(whole * 100)}% {idx or 1}/{n or 1}"))
                    speed = (d.get("_speed_str") or "").strip()
                    eta = (d.get("_eta_str") or "").strip()
                    emit(("status", prefix + T("กำลังโหลด{part}  {pct}%   {speed}   เหลือ {eta}", part=part, pct=f"{pct * 100:5.1f}", speed=speed, eta=eta)))
            elif d["status"] == "finished":
                emit(("progress", 1.0))
                if (d.get("info_dict") or {}).get("id") == cur["id"]:
                    cur["done"] += 1

        def pp_hook(d):
            i = (d.get("info_dict") or {}).get("playlist_index")
            if d.get("postprocessor") == "MoveFiles" and d["status"] == "finished":  # ขั้นสุดท้ายของคลิปนี้
                mark(i, "ok")
            else:
                begin(i)
            if d["status"] == "started":
                emit(("busy", None))
                emit(("status", T("กำลังรวม/แปลงไฟล์…")))

        name = "%(title)s.%(ext)s"
        if self.is_playlist:
            name = "%(playlist_title)s/" + ("%(playlist_index)02d - " if self.pl_naming == "index" else "") \
                + "%(title)s.%(ext)s"
        elif cut:  # ใส่ช่วงเวลาในชื่อไฟล์ (ชื่อไฟล์ใช้ : ไม่ได้)
            name = f"%(title)s ({cut_label(cut)}).%(ext)s"
        o = self.base_opts() | {
            "outtmpl": str(folder / name),
            "noplaylist": not self.is_playlist,
            "progress_hooks": [hook],
            "postprocessor_hooks": [pp_hook],
            "format_sort": ["res", "vcodec:h264", "acodec:m4a"],
            "ignoreerrors": self.is_playlist,  # เพลย์ลิสต์: คลิปไหนเสียข้ามไป
            "concurrent_fragment_downloads": 4,  # ไฟล์ที่ YouTube ส่งมาเป็นท่อนเล็ก ๆ: โหลดทีละ 4 ท่อนพร้อมกัน
        }
        if self.is_playlist and len(self.pl_sel) < len(self.pl_entries):  # เฉพาะคลิปที่ติ๊ก
            o["playlist_items"] = ",".join(str(i) for i in sorted(self.pl_sel))
        if opt["kind"] == "video":
            ext = opt.get("ext", "mp4")
            o["format"] = opt["format"]
            o["merge_output_format"] = ext
            if ext == "mkv":  # ไฟล์ที่มีภาพ+เสียงในตัว (ไม่ต้องรวม) ยังเป็น mp4: เปลี่ยนกล่องเป็น mkv ไม่แปลงภาพ/เสียง
                o["postprocessors"] = [{"key": "FFmpegVideoRemuxer", "preferedformat": "mkv"}]
            if ext == "webm":  # เลือกภาพ VP9 + เสียง Opus ก่อน  ถ้าคลิปไม่มี: รวมเป็น mkv แล้วแปลงเป็น webm
                o["format_sort"] = ["res", "vcodec:vp9", "acodec:opus"]
                o["merge_output_format"] = "webm/mkv"
                o["postprocessors"] = [{"key": "FFmpegVideoConvertor", "preferedformat": "webm"}]
        elif opt["kind"] == "sep":  # โหลดเสียงไว้ในโฟลเดอร์ชั่วคราว แล้วค่อยแยก
            tmp = tempfile.mkdtemp(prefix="ytsep_")
            o["outtmpl"] = os.path.join(tmp, "source.%(ext)s")
            o["format"] = opt.get("video_format") or "bestaudio/best"
            if opt.get("video_format"):
                o["merge_output_format"] = "mp4"
        else:  # เสียง: แปลงเป็นนามสกุลที่เลือก (ตรงกับต้นฉบับอยู่แล้ว = ไม่แปลง)
            o["format"] = opt.get("format") or "bestaudio/best"
            pp = {"key": "FFmpegExtractAudio", "preferredcodec": opt["codec"]}
            if opt.get("bitrate"):
                pp["preferredquality"] = opt["bitrate"]
            o["postprocessors"] = [pp, {"key": "FFmpegMetadata"}]
        if cut:
            o["download_ranges"] = yt_dlp.utils.download_range_func(None, [cut])
            # วิดีโอ: เข้ารหัสใหม่ตรงจุดตัด ไม่อย่างนั้นภาพจะเริ่มคลาดไปหลายวินาที
            o["force_keyframes_at_cuts"] = opt["kind"] == "video" or bool(opt.get("video_format"))
        try:
            code = None
            if info is not None:
                try:
                    with yt_dlp.YoutubeDL(o) as ydl:
                        ydl.process_ie_result(ydl.sanitize_info(info, True), download=True)
                        code = ydl._download_retcode
                except yt_dlp.utils.DownloadCancelled:
                    raise
                except Exception:  # ข้อมูลที่อ่านไว้ใช้ไม่ได้แล้ว (เช่น ลิงก์ไฟล์หมดอายุ): อ่านใหม่แบบเดิม
                    if self.cancel.is_set():
                        raise yt_dlp.utils.DownloadCancelled()
            if code is None:
                with yt_dlp.YoutubeDL(o) as ydl:
                    code = ydl.download([url])
            if opt["kind"] == "sep" and not code and not self.cancel.is_set():
                src = next((str(f) for f in Path(tmp).glob("source.*")), None)
                if not src:
                    raise RuntimeError(T("หาไฟล์เสียงที่โหลดมาไม่เจอ"))
                base = safe_name(self.info_title)
                if cut:
                    base += f" ({cut_label(cut)})"
                self.separate_job(src, base, folder, opt["model"], tmp, start=0.25)
                return
            close_items(self.cancel.is_set())
            if self.cancel.is_set():
                emit(("finish", (T("หยุดแล้ว"), MUTED)))
            elif code:
                emit(("finish", (T("โหลดเสร็จบางส่วน มีบางคลิปที่โหลดไม่ได้"), BAD)))
            else:
                emit(("finish", (T("✔ ดาวน์โหลดเสร็จแล้ว"), GOOD)))
        except yt_dlp.utils.DownloadCancelled:
            close_items(True)
            emit(("finish", (T("หยุดแล้ว"), MUTED)))
        except Exception as e:
            close_items(False)
            emit(("finish", (T("✘ ไม่สำเร็จ: ") + str(e).replace("ERROR: ", "")[:200], BAD)))

    # ---------- ลากไฟล์/ลิงก์มาวาง ----------
    def setup_drop(self):
        if not TkinterDnD:
            return
        try:
            self.TkdndVersion = TkinterDnD._require(self)
            self.drop_target_register(DND_FILES, DND_TEXT)
        except Exception:
            return
        self.dnd_bind("<<DropEnter>>", self.drop_enter)
        self.dnd_bind("<<DropLeave>>", self.drop_leave)
        self.dnd_bind("<<Drop>>", self.on_drop)
        self.build_drop_cover()

    def build_drop_cover(self):
        """ป้ายเต็มหน้าต่างตอนลากไฟล์เข้ามา"""
        if not getattr(self, "TkdndVersion", None):
            return
        self.drop_cover = Box(self)
        box = tk.Frame(self.drop_cover, bg=CARD_SEL, bd=0, highlightthickness=S(3), highlightbackground=ACCENT)
        box.place(relx=0.5, rely=0.5, relwidth=0.9, relheight=0.9, anchor="center")
        mid = Box(box, bg=CARD_SEL)
        mid.place(relx=0.5, rely=0.5, anchor="center")
        L(mid, "♪", 56, "bold", color=ACCENT, bg=CARD_SEL).pack()
        self.drop_title = L(mid, T("ปล่อยเพื่อแยกเสียงร้อง"), 24, "bold", color=TEXT, bg=CARD_SEL)
        self.drop_title.pack(pady=(S(4), S(8)))
        L(mid, T("ไฟล์เพลงหรือคลิป เช่น mp3 · m4a · wav · flac · mp4 · mkv · mov"), 13, bg=CARD_SEL).pack()
        L(mid, T("ลากลิงก์ YouTube มาวางก็ได้ จะอ่านลิงก์ให้เลย"), 13, bg=CARD_SEL).pack(pady=(S(2), 0))

    def drop_enter(self, event):
        if self.busy:
            self.drop_title.configure(text=T("รอให้งานที่ทำอยู่เสร็จก่อน"), fg=BAD)
        else:
            self.drop_title.configure(text=T("ปล่อยเพื่อแยกเสียงร้อง"), fg=TEXT)
        self.drop_cover.place(x=0, y=0, relwidth=1, relheight=1)
        self.drop_cover.lift()
        return event.action

    def drop_leave(self, event):
        self.drop_cover.place_forget()
        return event.action

    def on_drop(self, event):
        self.drop_cover.place_forget()
        data = event.data or ""
        # ทำต่อหลังจบการลาก: ถ้าเปิดกล่องข้อความระหว่างลาก Explorer จะค้างรอ
        self.after(50, lambda: self.handle_drop(data))
        return event.action

    def handle_drop(self, data: str):
        if self.busy:
            self.set_status(T("กำลังทำงานอยู่ รอให้เสร็จก่อนแล้วค่อยลากไฟล์ใหม่"), BAD)
            return
        # รูปแบบที่ได้: {C:/มี ช่องว่าง/a.mp3} C:/b.mp3  (ไม่ใช้ splitlist เพราะจะกิน \ ในที่อยู่ไฟล์)
        items = [a or b for a, b in re.findall(r"\{([^}]*)\}|(\S+)", data)]
        files = [p for p in items if os.path.isfile(p)]
        if files:
            media = [p for p in files if Path(p).suffix.lower() in MEDIA_EXT]
            if not media:
                self.set_status(T("✘ {name} ไม่ใช่ไฟล์เพลงหรือคลิป", name=Path(files[0]).name), BAD)
                return
            if self.page_key != "separate":
                self.set_mode("separate")
            self.add_sep_files(media)
            return
        text = data.strip().strip("{}")
        if re.match(r"https?://", text):
            self.entry.delete(0, "end")
            self.entry.insert(0, text.split()[0])
            if self.page_key not in ("download", "separate"):
                self.set_mode(self.mode)
            self.fetch()
        else:
            self.set_status(T("ลากมาได้แค่ไฟล์เพลง/คลิป หรือลิงก์ YouTube"), BAD)

    # ---------- แยกเสียงร้อง/ดนตรี ----------
    def check_ai(self) -> bool:
        if not fast_ready():
            messagebox.showerror(T("ยังไม่ได้ติดตั้งตัวแยกเสียง"),
                                 T("ไฟล์ของตัวแยกเสียงไม่ครบ ให้ติดตั้งโปรแกรมใหม่อีกครั้ง"), parent=self)
            return False
        return True

    # ---------- ชุด AI เพิ่ม (PyTorch + audio-separator) โหลดในโปรแกรม ----------
    def python_exe(self) -> Path:
        py = Path(sys.executable)
        if py.name.lower() == "pythonw.exe" and (py.parent / "python.exe").exists():
            py = py.parent / "python.exe"
        return py

    def start_addon(self, key: str):
        if self.busy:
            self.set_status(T("รอให้งานที่ทำอยู่เสร็จก่อน"), BAD)
            return
        r = self.addon_rows[key]
        r["btn"].pack_forget()
        r["bar"].set(0)
        r["pct"].configure(text="0%")
        r["prog"].pack()
        for k, x in self.addon_rows.items():
            if k != key:
                x["btn"].configure(state="disabled", fg_color=LINE2)
        self.cancel.clear()
        self.set_busy(True)
        self.stop_btn.configure(state="normal")
        threading.Thread(target=self.addon_worker, args=(key,), daemon=True).start()

    def npu_worker(self):
        """เธรดเบื้องหลัง: โหลด OpenVINO ไว้ในโฟลเดอร์ npu (แยกจากไลบรารีหลัก) ตัดส่วนที่ไม่ใช้ แล้วลองเปิด NPU"""
        emit = self.events.put
        tmp = APP_DIR / "npu.tmp"

        def prog(frac, text):
            emit(("addon", ("npu", frac)))
            emit(("status", text))

        try:
            shutil.rmtree(tmp, ignore_errors=True)
            if not self.pip_run(["--no-deps", "--target", str(tmp), NPU_PKG],
                                T("ประมวลผลด้วย NPU: กำลังโหลด"), on_progress=prog):
                shutil.rmtree(tmp, ignore_errors=True)
                emit(("addon_fail", "npu"))
                emit(("finish", (T("ยกเลิกแล้ว"), MUTED)))
                return
            emit(("status", T("ประมวลผลด้วย NPU: กำลังติดตั้ง…")))
            ov = tmp / "openvino"
            for d in ("include", "tools"):
                shutil.rmtree(ov / d, ignore_errors=True)
            for f in (ov / "libs").iterdir():
                if f.name in NPU_DROP or f.suffix == ".lib":
                    f.unlink()
            # ลองเปิดดูว่าเห็น NPU จริง
            code = ("import os,sys;d=sys.argv[1];sys.path.insert(0,d);"
                    "os.add_dll_directory(os.path.join(d,'openvino','libs'));"
                    "import openvino as ov;print('NPU' in ov.Core().available_devices)")
            no_win = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            r = subprocess.run([str(self.python_exe()), "-c", code, str(tmp)], capture_output=True, creationflags=no_win)
            if b"True" not in r.stdout:
                raise RuntimeError(T("ไม่พบ NPU (อาจต้องอัปเดตไดรเวอร์ Intel NPU)") + " "
                                   + r.stderr.decode("utf-8", "replace").strip()[-150:])
            shutil.rmtree(NPU_DIR, ignore_errors=True)
            os.replace(tmp, NPU_DIR)
            self.device = "npu"
            emit(("finish", (T("✔ โหลด{name}แล้ว", name=T("ประมวลผลด้วย NPU")), GOOD)))
            emit(("addon_done", "npu"))
        except Exception as e:
            shutil.rmtree(tmp, ignore_errors=True)
            emit(("addon_fail", "npu"))
            emit(("finish", (T("✘ โหลดส่วนเสริมไม่สำเร็จ: ") + str(e)[:220], BAD)))

    def addon_worker(self, key: str):
        """เธรดเบื้องหลัง: โหลดชุด AI (ถ้ายังไม่มี) แล้วโหลดโมเดลของส่วนเสริม (แปลงเป็น 16 บิต)"""
        if key == "npu":
            return self.npu_worker()
        emit = self.events.put
        name = T(next(n for k, n, _d, _m in ADDONS if k == key))

        def prog(frac, text):
            emit(("addon", (key, frac)))
            emit(("status", text))

        try:
            models = [m for m in next(m for k, _n, _d, m in ADDONS if k == key) if not (MODEL_DIR / m).is_file()]
            steps = (0 if self.pack_ok else 2) + len(models)
            n = 0
            if not self.pack_ok:
                spec = json.loads((APP_DIR / "ai_pack.json").read_text(encoding="utf-8"))
                # NVIDIA: PyTorch รุ่น CUDA (2 GB)  ยี่ห้ออื่น/ไม่มีการ์ดจอ: รุ่น CPU (300 MB) RoFormer ไปรันบน DirectML แทน
                index = "https://download.pytorch.org/whl/" + ("cu130" if self.has_nvidia else "cpu")
                for args in (["--no-deps", "--index-url", index] + spec["torch"][:1],
                             ["--no-deps"] + spec["torch"][1:] + spec["libs"]):
                    n += 1
                    label = T("{name}: กำลังโหลดชุด AI (ขั้น {i}/{n})", name=name, i=n, n=steps)
                    if not self.pip_run(args, label, on_progress=prog):
                        emit(("addon_fail", key))
                        emit(("finish", (T("ยกเลิกแล้ว"), MUTED)))
                        return
                no_win = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                r = subprocess.run([str(self.python_exe()), "-c", "import torch, audio_separator.separator"],
                                   capture_output=True, creationflags=no_win)
                if r.returncode:
                    raise RuntimeError(r.stderr.decode("utf-8", "replace").strip()[-220:])
            if models:
                if not self.fetch_models(models, name, n, steps, prog):
                    emit(("addon_fail", key))
                    emit(("finish", (T("ยกเลิกแล้ว"), MUTED)))
                    return
            emit(("finish", (T("✔ โหลด{name}แล้ว", name=name), GOOD)))
            emit(("addon_done", key))
        except Exception as e:
            emit(("addon_fail", key))
            emit(("finish", (T("✘ โหลดส่วนเสริมไม่สำเร็จ: ") + str(e)[:220], BAD)))

    def fetch_models(self, models: list, name: str, done: int, steps: int, prog) -> bool:
        """โหลดโมเดลผ่าน separate.py --fetch (โหลดจาก Hugging Face แล้วแปลงเป็น 16 บิต)  คืน False ถ้าถูกยกเลิก"""
        no_win = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        proc = subprocess.Popen([str(self.python_exe()), str(APP_DIR / "separate.py"), "--fetch", str(MODEL_DIR)] + models,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=no_win,
                                env=os.environ | {"PYTHONIOENCODING": "utf-8"})

        def watch_cancel():
            while proc.poll() is None:
                if self.cancel.wait(0.3):
                    proc.kill()
                    return

        threading.Thread(target=watch_cancel, daemon=True).start()
        fail, tail = "", []
        for raw in proc.stdout:
            kind, _, rest = raw.decode("utf-8", "replace").strip().partition(" ")
            if kind == "PCT":
                i, pct, got, total = rest.split()
                label = T("{name}: กำลังโหลดโมเดล (ขั้น {i}/{n})", name=name, i=done + int(i), n=steps)
                prog(int(pct) / 100, f"{label}…  {pct}%  ({human_size(int(got))} / {human_size(int(total))})")
            elif kind == "ONNX":
                label = T("{name}: กำลังเตรียมโมเดลสำหรับการ์ดจอ (ขั้น {i}/{n})", name=name, i=done + int(rest), n=steps)
                prog(1.0, label + "…")
            elif kind == "CONVERT":
                label = T("{name}: กำลังย่อโมเดล (ขั้น {i}/{n})", name=name, i=done + int(rest), n=steps)
                prog(1.0, label + "…")
            elif kind == "FAIL":
                fail = rest
            elif kind:
                tail = (tail + [raw.decode("utf-8", "replace").strip()])[-3:]
        proc.wait()
        if self.cancel.is_set():
            return False
        if proc.returncode:
            raise RuntimeError(fail or " ".join(tail)[-220:])
        return True

    def pip_run(self, args: list, label: str, on_progress=None) -> bool:
        """รัน pip ในเธรดเบื้องหลัง แสดงเปอร์เซ็นต์ที่โหลด  คืน False ถ้าถูกหยุด"""
        emit = self.events.put
        no_win = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        cmd = [str(self.python_exe()), "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
               "--no-cache-dir", "--progress-bar", "raw", "--timeout", "60", "--retries", "10"] + args
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=no_win,
                                env=os.environ | {"PYTHONIOENCODING": "utf-8"})

        def watch_cancel():
            while proc.poll() is None:
                if self.cancel.wait(0.3):
                    proc.kill()
                    return

        threading.Thread(target=watch_cancel, daemon=True).start()
        tail: list[str] = []
        for raw in proc.stdout:
            line = raw.decode("utf-8", "replace").strip()
            m = re.match(r"Progress (\d+) of (\d+)", line)
            if m and int(m[2]):
                done, total = int(m[1]), int(m[2])
                text = T("{label}…  {pct}%  ({got} / {total})", label=label, pct=done * 100 // total,
                         got=human_size(done), total=human_size(total))
                if on_progress:
                    on_progress(done / total, text)
                else:
                    emit(("progress", done / total))
                    emit(("status", text))
            elif line:
                tail = (tail + [line])[-4:]
                if line.startswith(("Collecting", "Downloading")):
                    emit(("busy", None))
                    emit(("status", label + "…"))
        proc.wait()
        if self.cancel.is_set():
            return False
        if proc.returncode:
            raise RuntimeError(" ".join(tail)[-220:])
        return True

    # ---------- อัปเดต (yt-dlp: ตัวโหลดจาก YouTube ซึ่ง YouTube เปลี่ยนระบบบ่อย) ----------
    @staticmethod
    def ytdlp_version() -> str:
        try:
            return md.version("yt-dlp")
        except Exception:
            return getattr(getattr(yt_dlp, "version", None), "__version__", "?")

    @staticmethod
    def ver_tuple(v: str) -> tuple:
        return tuple(int(x) for x in re.findall(r"\d+", v))

    def has_update(self) -> bool:
        """yt-dlp มีรุ่นใหม่"""
        return bool(self.latest) and not self.updated and \
            self.ver_tuple(self.latest) > self.ver_tuple(self.ytdlp_version())

    def app_update(self) -> bool:
        """ตัวโปรแกรม Melodrop มีรุ่นใหม่ใน GitHub Releases"""
        return bool(self.app_latest) and self.ver_tuple(self.app_latest["version"]) > self.ver_tuple(APP_VERSION)

    @staticmethod
    def installed() -> bool:
        """ลงจากตัวติดตั้ง (มีตัวถอนการติดตั้งข้าง Melodrop.exe) ไม่ใช่รันจากโค้ด"""
        return (APP_DIR.parent / "Melodrop.exe").exists() and any(APP_DIR.parent.glob("unins*.exe"))

    def start_check(self, manual: bool):
        if self.checking:
            return
        self.checking = manual
        self.paint_update()
        threading.Thread(target=self.check_update, args=(manual,), daemon=True).start()

    def check_update(self, manual: bool = False):
        """เธรดเบื้องหลัง: รุ่นล่าสุดของ yt-dlp (PyPI) และของ Melodrop (GitHub Releases)
        เปิดโปรแกรม: เช็กเงียบ ๆ  กดปุ่มเช็ก: บอกผลเสมอ (ไม่มีเน็ตก็บอก)"""
        def get(url):
            req = urllib.request.Request(url, headers={"User-Agent": "Melodrop", "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)

        yt, app_info, ok = None, None, False
        try:
            yt = get("https://pypi.org/pypi/yt-dlp/json")["info"]["version"]
            ok = True
        except Exception:
            pass
        try:
            rel = get(RELEASES_API)
            ok = True
            assets = {a.get("name", ""): a for a in rel.get("assets") or []}
            exe = next((a for n, a in assets.items() if n.lower().endswith(".exe")), None)
            app_info = {"version": (rel.get("tag_name") or "").lstrip("vV"), "page": rel.get("html_url") or RELEASES_PAGE,
                        "url": exe and exe.get("browser_download_url"), "size": exe and exe.get("size")}
            # update.json: รหัสชุดเครื่องมือของรุ่นใหม่ + ไฟล์โค้ดอย่างเดียว (เทียบกับเครื่องนี้ว่าต้องโหลดอะไร)
            if "update.json" in assets:
                man = get(assets["update.json"]["browser_download_url"])
                z = assets.get((man.get("update") or {}).get("asset", ""))
                app_info |= {"version": man.get("version") or app_info["version"], "runtime": man.get("runtime"),
                             "zip_url": z and z.get("browser_download_url"),
                             "zip_size": (man.get("update") or {}).get("size"),
                             "zip_sha": (man.get("update") or {}).get("sha256")}
        except urllib.error.HTTPError as e:  # 404 = ยังไม่มี Release
            ok = ok or e.code == 404
        except Exception:
            pass
        self.events.put(("latest", (yt, app_info, ok, manual)))

    def paint_update(self):
        if not hasattr(self, "upd_lbl"):
            return
        news = self.app_update() or self.has_update()
        if self.checking:
            text = T("กำลังเช็กอัปเดต…")
        elif self.updated:
            text = T("อัปเดตแล้ว เปิดโปรแกรมใหม่เพื่อใช้รุ่นใหม่")
        elif self.app_update():
            v, info = self.app_latest["version"], self.app_latest
            if self.light_ok():
                text = T("มี Melodrop รุ่นใหม่ {v} · อัปเดตเฉพาะโปรแกรม ({s})", v=v, s=human_size(info.get("zip_size") or 0))
                if self.has_update():
                    text += T(" + ตัวโหลด YouTube")
            elif self.installed() and info.get("url"):
                text = T("มี Melodrop รุ่นใหม่ {v} · ต้องโหลดชุดติดตั้งใหม่ ({s})", v=v, s=human_size(info.get("size") or 0))
            else:
                text = T("มี Melodrop รุ่นใหม่ {v}", v=v)
        elif self.has_update():
            text = T("มีอัปเดตใหม่")
        elif self.check_state == "fail":
            text = T("เช็กไม่ได้ ตรวจการเชื่อมต่ออินเทอร์เน็ตแล้วลองใหม่")
        elif self.check_state == "ok":
            text = T("เป็นรุ่นล่าสุดแล้ว")
        else:
            text = ""
        self.upd_lbl.configure(text=text, fg=ACCENT if news else BAD if self.check_state == "fail" else MUTED)
        if text:
            self.upd_lbl.pack(fill="x", pady=(S(4), 0))
        else:
            self.upd_lbl.pack_forget()
        self.chk_btn.configure(state="disabled" if self.checking else "normal")
        if news and not self.updated:
            self.upd_btn.pack(side="right", padx=(0, S(8)))
        else:
            self.upd_btn.pack_forget()

    @staticmethod
    def local_runtime() -> str | None:
        """รหัสชุดเครื่องมือที่ลงไว้ในเครื่องนี้ (ตัวติดตั้งเขียนไว้ใน runtime.json)"""
        try:
            return json.loads((APP_DIR.parent / "runtime.json").read_text(encoding="utf-8")).get("runtime")
        except Exception:
            return None

    def light_ok(self) -> bool:
        """รุ่นใหม่ใช้ชุดเครื่องมือเดิม = โหลดแค่โค้ดโปรแกรมพอ"""
        info = self.app_latest or {}
        return (self.installed() and bool(info.get("zip_url")) and bool(info.get("runtime"))
                and info.get("runtime") == self.local_runtime())

    def do_update(self):
        """ปุ่มอัปเดต: เทียบกับเครื่องนี้ แล้วโหลดเฉพาะส่วนที่ต้องใช้
        โค้ดเปลี่ยนอย่างเดียว = ไฟล์เล็ก  ชุดเครื่องมือเปลี่ยน = ตัวติดตั้งเต็ม  มีแค่ yt-dlp = อัปเดต yt-dlp"""
        if self.app_update():
            if self.light_ok():
                self.update_light()
            else:
                self.update_app()
        else:
            self.update_ytdlp()

    def update_light(self):
        info = self.app_latest
        if self.busy:
            self.set_status(T("รอให้งานที่ทำอยู่เสร็จก่อน"), BAD)
            return
        if not messagebox.askyesno(
                T("อัปเดต Melodrop"),
                T("อัปเดตเป็น Melodrop {v}?\nโหลดเฉพาะส่วนที่เปลี่ยน ({s}) แล้วโปรแกรมจะเปิดใหม่เอง",
                  v=info["version"], s=human_size(info.get("zip_size") or 0)), parent=self):
            return
        self.cancel.clear()
        self.set_busy(True)
        self.bar.set(0)
        self.events.put(("stoppable", None))
        also_ytdlp = self.has_update()

        def work():
            import hashlib

            try:
                if also_ytdlp:  # ตัวโหลด YouTube ก่อน (ไม่สำเร็จก็อัปเดตโปรแกรมต่อได้)
                    try:
                        user = ["--user"] if site.ENABLE_USER_SITE and yt_dlp.__file__.startswith(
                            site.getusersitepackages()) else []
                        self.pip_run(user + ["-U", "yt-dlp", "yt-dlp-ejs"], T("กำลังอัปเดตตัวโหลด YouTube"))
                    except Exception:
                        pass
                self.events.put(("status", T("กำลังโหลด Melodrop {v}…", v=info["version"])))
                req = urllib.request.Request(info["zip_url"], headers={"User-Agent": "Melodrop"})
                with urllib.request.urlopen(req, timeout=60) as r:
                    data = r.read()
                if self.cancel.is_set():
                    raise yt_dlp.utils.DownloadCancelled()
                if info.get("zip_sha") and hashlib.sha256(data).hexdigest() != info["zip_sha"]:
                    raise RuntimeError(T("ไฟล์อัปเดตไม่ตรงกับที่ประกาศไว้ ลองใหม่อีกครั้ง"))
                self.apply_code(data)
                self.events.put(("restart", None))
            except yt_dlp.utils.DownloadCancelled:
                self.events.put(("finish", (T("หยุดแล้ว"), MUTED)))
            except Exception as e:
                self.events.put(("finish", (T("✘ อัปเดตไม่สำเร็จ: ") + str(e)[:200], BAD)))

        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def apply_code(data: bytes):
        """แทนไฟล์โค้ดด้วยของใหม่จาก zip (สำรองของเดิมไว้ ถ้าพลาดคืนของเดิม)"""
        import io as _io
        import zipfile

        root = APP_DIR.parent
        ok_name = re.compile(r"^(app/[A-Za-z0-9_.-]+\.(pyw|py|json|ico)|LICENSE|THIRD_PARTY_NOTICES\.md)$")
        with zipfile.ZipFile(_io.BytesIO(data)) as z:
            files = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}
        bad = [n for n in files if not ok_name.match(n)]
        if bad or not files:
            raise RuntimeError(T("ไฟล์อัปเดตไม่ถูกต้อง"))
        backup = root / ".update_backup"
        shutil.rmtree(backup, ignore_errors=True)
        done = []
        try:
            for n, b in files.items():
                dst = root / n
                if dst.exists():
                    (backup / n).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(dst, backup / n)
                tmp = dst.with_name(dst.name + ".new")
                tmp.write_bytes(b)
                os.replace(tmp, dst)
                done.append(n)
        except Exception:
            for n in done:  # คืนของเดิม
                try:
                    if (backup / n).exists():
                        shutil.copy2(backup / n, root / n)
                except OSError:
                    pass
            raise

    def update_app(self):
        info = self.app_latest
        if not self.installed() or not info.get("url"):  # รันจากโค้ด / Release ไม่มีตัวติดตั้ง: เปิดหน้าเว็บแทน
            import webbrowser

            webbrowser.open(info.get("page") or RELEASES_PAGE)
            return
        if self.busy:
            self.set_status(T("รอให้งานที่ทำอยู่เสร็จก่อน"), BAD)
            return
        if not messagebox.askyesno(
                T("อัปเดต Melodrop"),
                T("ดาวน์โหลดและติดตั้ง Melodrop {v}?\nโปรแกรมจะปิดเองตอนเริ่มติดตั้ง (การตั้งค่าและส่วนเสริมยังอยู่ครบ)",
                  v=info["version"]), parent=self):
            return
        self.cancel.clear()
        self.set_busy(True)
        self.bar.set(0)
        self.events.put(("stoppable", None))

        def work():
            dest = Path(tempfile.gettempdir()) / f"Melodrop-Setup-{info['version']}.exe"
            part = dest.with_suffix(".part")
            try:
                req = urllib.request.Request(info["url"], headers={"User-Agent": "Melodrop"})
                with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
                    total = int(r.headers.get("Content-Length") or info.get("size") or 0)
                    got = 0
                    while True:
                        if self.cancel.is_set():
                            raise yt_dlp.utils.DownloadCancelled()
                        chunk = r.read(1 << 18)
                        if not chunk:
                            break
                        f.write(chunk)
                        got += len(chunk)
                        if total:
                            self.events.put(("progress", got / total))
                            self.events.put(("status", T("กำลังโหลด Melodrop {v}…  {pct}%", v=info["version"],
                                                         pct=f"{got / total * 100:.0f}")))
                if total and got < total:
                    raise RuntimeError(T("โหลดไม่ครบ"))
                os.replace(part, dest)
                self.events.put(("run_setup", str(dest)))
            except yt_dlp.utils.DownloadCancelled:
                self.events.put(("finish", (T("หยุดแล้ว"), MUTED)))
            except Exception as e:
                self.events.put(("finish", (T("✘ อัปเดตไม่สำเร็จ: ") + str(e)[:200], BAD)))
            finally:
                try:
                    part.unlink()
                except OSError:
                    pass

        threading.Thread(target=work, daemon=True).start()

    def update_ytdlp(self):
        if self.busy:
            self.set_status(T("รอให้งานที่ทำอยู่เสร็จก่อน"), BAD)
            return
        self.cancel.clear()
        self.set_busy(True)
        self.set_status(T("กำลังอัปเดต…"))
        self.events.put(("busy", None))

        def work():
            try:
                # ตอนรันจากโค้ด yt-dlp อยู่ในโฟลเดอร์ของผู้ใช้ (--user) ต้องอัปเดตที่เดียวกัน
                user = ["--user"] if site.ENABLE_USER_SITE and yt_dlp.__file__.startswith(site.getusersitepackages()) else []
                ok = self.pip_run(user + ["-U", "yt-dlp", "yt-dlp-ejs"], T("กำลังอัปเดต"))
                if ok:
                    self.events.put(("updated", None))
                self.events.put(("finish", (T("✔ อัปเดตแล้ว เปิดโปรแกรมใหม่เพื่อใช้รุ่นใหม่") if ok
                                            else T("หยุดแล้ว"), GOOD if ok else MUTED)))
            except Exception as e:
                self.events.put(("finish", (T("✘ อัปเดตไม่สำเร็จ: ") + str(e)[:200], BAD)))

        threading.Thread(target=work, daemon=True).start()

    def separate_local(self):
        """เลือกไฟล์ในเครื่อง (ยังไม่เริ่ม รอกดแยกเสียง) เลือกทีละหลายไฟล์ได้"""
        if self.busy:
            return
        paths = filedialog.askopenfilenames(
            parent=self, title=T("เลือกไฟล์เพลงหรือคลิป"),
            filetypes=[(T("เพลง/คลิป"), "*.mp3 *.m4a *.wav *.flac *.ogg *.opus *.webm *.aac *.wma *.mp4 *.mkv *.mov *.avi"),
                       (T("ทุกไฟล์"), "*.*")],
        )
        if paths:
            self.add_sep_files(list(paths))

    def add_sep_files(self, paths: list):
        """เพิ่มไฟล์ที่จะแยกเสียง (ไฟล์ที่มีอยู่แล้วไม่เพิ่มซ้ำ)"""
        have = {os.path.normcase(os.path.abspath(p)) for p in self.sep_files}
        for p in paths:
            key = os.path.normcase(os.path.abspath(p))
            if key not in have:
                have.add(key)
                self.sep_files.append(p)
        self.local_changed()

    def remove_sep_file(self, path: str):
        if not self.busy:
            self.sep_files = [p for p in self.sep_files if p != path]
            self.local_changed()

    def set_sep_file(self, path: str | None):
        """ไฟล์ที่จะแยกเสียง: เลือกไฟล์แล้ว ข้อมูลคลิปจากลิงก์ซ่อนไว้ (ใช้ไฟล์นี้แทน)  None = เอาออกทั้งหมด กลับไปใช้ลิงก์"""
        self.sep_files = [path] if path else []
        self.local_changed()

    def local_changed(self):
        self.queue_state = {p: st for p, st in self.queue_state.items() if p in self.sep_files and st == "fail"}
        self.paint_local()
        n = len(self.sep_files)
        if n > 1:
            self.set_status(T("เลือกไว้ {n} ไฟล์ กดแยกเสียงเพื่อแยกต่อคิว แล้วบันทึกผลให้เลย", n=n))
        else:
            self.set_status(T("เลือกไฟล์แล้ว กดแยกเสียงได้เลย") if n else self.hint())
        self.layout()
        self.refresh_action()

    def paint_local(self):
        """ส่วน "จากไฟล์ในเครื่อง" ตามไฟล์ที่เลือกไว้: ยังไม่มี / ไฟล์เดียว (แยกแล้วเปิดหน้าต่างฟังผล) / หลายไฟล์ (คิว)"""
        files = self.sep_files
        n = len(files)
        if n == 0:
            self.local_lbl.configure(text="mp3 · m4a · wav · flac · mp4 · mkv · mov", font=TF(12))
        else:
            self.local_lbl.configure(text=Path(files[0]).name if n == 1 else T("{n} ไฟล์ในคิว", n=n),
                                     font=TF(13, "bold"))
        self.local_btn.configure(text=T("เพิ่มไฟล์…") if n else T("เลือกไฟล์…"))
        if n and not self.local_clear.winfo_manager():
            self.local_clear.pack(side="right", before=self.local_btn)
        elif not n:
            self.local_clear.pack_forget()
        inner = self.queue_list.inner
        for w in inner.winfo_children():
            w.destroy()
        self.queue_rows = {}
        if n < 2:
            self.queue_box.pack_forget()
            return
        row = None
        for i, p in enumerate(files, 1):
            row = Box(inner)
            row.pack(fill="x")
            L(row, f"{i:02d}", 12, anchor="w", width=3).pack(side="left", padx=(S(4), 0))
            x = L(row, "✕", 12, cursor="hand2", width=3)  # เอาไฟล์นี้ออกจากคิว
            x.pack(side="right")
            x.bind("<Button-1>", lambda _e, p=p: self.remove_sep_file(p))
            state = L(row, "", 12, anchor="e")
            state.pack(side="right", padx=(S(8), S(4)))
            L(row, Path(p).name, 13, color=TEXT, anchor="w").pack(side="left", fill="x", expand=True, pady=S(3))
            self.queue_rows[p] = state
        self.paint_queue()
        self.queue_dir.configure(text=T("ที่ {path}", path=self.short_path(self.sep_folder, 44)))
        inner.update_idletasks()
        self.queue_list.canvas.configure(height=min(n, 6) * row.winfo_reqheight())  # เกิน 6 ไฟล์: เลื่อนดู
        self.queue_box.pack(fill="x")
        self.queue_list.to_top()

    def paint_queue(self):
        look = {"run": (T("กำลังแยก…"), ACCENT), "ok": (T("✔ เสร็จ"), GOOD), "fail": (T("✘ ไม่สำเร็จ"), BAD)}
        for p, lbl in self.queue_rows.items():
            text, color = look.get(self.queue_state.get(p), ("", MUTED))
            lbl.configure(text=text, fg=color)

    def set_batch_fmt(self, f: str):
        self.batch_fmt = f
        self.paint_bfmt()
        self.save_cfg()

    def paint_bfmt(self):
        for f, b in self.bfmt_btns.items():
            on = f == self.batch_fmt
            b.configure(fg_color=ACCENT if on else CARD, hover_color=ACCENT_HOVER if on else LINE,
                        text_color=ON_ACCENT if on else MUTED)

    def pick_sep_folder(self):
        """ที่บันทึกผลแยกเสียง (ใช้ร่วมกับหน้าต่างผลการแยกเสียง)"""
        d = filedialog.askdirectory(parent=self, initialdir=self.sep_folder)
        if d:
            self.sep_folder = d
            self.queue_dir.configure(text=T("ที่ {path}", path=self.short_path(d, 44)))
            self.save_cfg()

    def sep_ready(self) -> bool:
        return bool(self.sep_file) or self.url_sep_ok()

    def sep_model(self) -> str:
        row = self.chosen.get(self.TABS[2])
        return row.opt["model"] if row else SEP_MODELS[0]["model"]

    def separate_file(self, path: str):
        if self.busy or not self.check_ai():
            return
        folder = Path(self.folder)
        folder.mkdir(parents=True, exist_ok=True)
        self.cancel.clear()
        self.job_pct = 0
        self.set_busy(True)
        self.bar.set(0)
        self.set_status(T("เตรียมไฟล์ {name}…", name=Path(path).name))
        tmp = tempfile.mkdtemp(prefix="ytsep_")
        threading.Thread(target=self.separate_job, daemon=True,
                         args=(path, safe_name(Path(path).stem), folder, self.sep_model(), tmp)).start()

    def separate_batch(self):
        """แยกเสียงทุกไฟล์ในคิวทีละไฟล์ แล้วบันทึกทุกส่วนลงโฟลเดอร์เลย (ไม่เปิดหน้าต่างฟังผล)"""
        if self.busy or not self.check_ai():
            return
        self.cancel.clear()
        self.job_pct = 0
        self.queue_state = {}
        self.paint_queue()
        self.set_busy(True)
        self.bar.set(0)
        threading.Thread(target=self.batch_job, daemon=True,
                         args=(list(self.sep_files), Path(self.sep_folder), self.sep_model(), self.batch_fmt)).start()

    def batch_job(self, paths: list, folder: Path, model: str, fmt: str):
        """เธรดเบื้องหลัง: ไฟล์ไหนไม่สำเร็จข้ามไปทำไฟล์ถัดไป  กดหยุด = เลิกทั้งคิว (ไฟล์ที่เสร็จแล้วไม่หาย)"""
        emit = self.events.put
        n, done, bad = len(paths), [], []
        for i, src in enumerate(paths):
            if self.cancel.is_set():
                break
            emit(("queue", (src, "run")))
            tmp = tempfile.mkdtemp(prefix="ytsep_")
            prefix = T("ไฟล์ {i}/{n} · ", i=i + 1, n=n)
            try:
                files, _video, _dur = self.run_separation(
                    src, tmp, model, lambda f, i=i: emit(("overall", (i + 0.97 * f) / n)), prefix)
                emit(("busy", None))
                emit(("status", prefix + T("กำลังบันทึก…")))
                folder.mkdir(parents=True, exist_ok=True)
                self.export_stems(files, safe_name(Path(src).stem), folder, fmt)
                done.append(src)
                emit(("queue", (src, "ok")))
            except yt_dlp.utils.DownloadCancelled:
                emit(("queue", (src, "")))
                break
            except Exception as e:
                bad.append(f"{Path(src).name}: {self.sep_error(e)}")
                emit(("queue", (src, "fail")))
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            emit(("overall", (i + 1) / n))
        emit(("queue_done", done))
        if bad:
            emit(("finish", (T("แยกเสียงเสร็จ {k} จาก {n} ไฟล์ · ✘ {err}", k=len(done), n=n, err=bad[0][:160]), BAD)))
        elif len(done) < n:
            emit(("finish", (T("หยุดแล้ว (เสร็จ {k} จาก {n} ไฟล์)", k=len(done), n=n), MUTED)))
        else:
            emit(("finish", (T("✔ แยกเสียงเสร็จ {n} ไฟล์ บันทึกไว้ที่ {path}", n=n, path=self.short_path(str(folder), 50)),
                             GOOD)))

    def export_stems(self, files: dict, base: str, folder: Path, fmt: str):
        """บันทึกผลแยก (WAV ชั่วคราว) ทุกส่วนเป็นไฟล์ชนิดที่เลือก ชื่อแบบเดียวกับที่หน้าต่างผลการแยกเสียงบันทึก"""
        ext = fmt.lower()
        codec = {"mp3": ["-c:a", "libmp3lame", "-b:a", "320k"], "wav": ["-c:a", "pcm_s16le"], "flac": ["-c:a", "flac"]}[ext]
        no_win = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        for k in Player.ORDER:
            if k not in files:
                continue
            stem = f"{base} ({T(Player.NAMES[k])})"
            dest, i = folder / f"{stem}.{ext}", 2
            while dest.exists():
                dest = folder / f"{stem} ({i}).{ext}"
                i += 1
            r = subprocess.run([self.ffmpeg or "ffmpeg", "-v", "error", "-y", "-i", files[k]] + codec + [str(dest)],
                               capture_output=True, creationflags=no_win)
            if r.returncode:
                raise RuntimeError(r.stderr.decode("utf-8", "replace").strip()[-150:])

    @staticmethod
    def sep_error(e: Exception) -> str:
        return T("แบบที่เลือกต้องโหลดชุด AI เพิ่มก่อน") if "NEED_AI_PACK" in str(e) else str(e)[:220]

    def separate_job(self, src: str, base: str, folder: Path, model: str, tmp: str, start: float = 0.0):
        """เธรดเบื้องหลัง: แยกเสียง > เปิดหน้าต่างฟัง
        start = เปอร์เซ็นต์รวมที่ทำไปแล้ว (แยกจากลิงก์: โหลดคลิปคือ 25% แรก)"""
        emit = self.events.put
        try:
            # ส่วนแยกเสียงที่ทำไปแล้ว 0..1 > เปอร์เซ็นต์รวม start..95%
            files, video, dur = self.run_separation(
                src, tmp, model, lambda f: emit(("overall", start + (0.95 - start) * f)))
            emit(("status", T("กำลังเตรียมเครื่องเล่น…")))
            emit(("overall", 0.97))
            pcm = load_pcms(self.ffmpeg or "ffmpeg", files)
            peaks = {k: pcm_peaks(a) for k, a in pcm.items()}
            dur = max(len(a) for a in pcm.values()) / Player.SR or dur
            emit(("separated", (base, files, pcm, peaks, dur, tmp, video)))
            emit(("finish", (T("✔ แยกเสียงเสร็จแล้ว"), GOOD)))
        except yt_dlp.utils.DownloadCancelled:
            shutil.rmtree(tmp, ignore_errors=True)
            emit(("finish", (T("หยุดแล้ว"), MUTED)))
        except Exception as e:
            shutil.rmtree(tmp, ignore_errors=True)
            emit(("finish", (T("✘ แยกเสียงไม่สำเร็จ: ") + self.sep_error(e), BAD)))

    def run_separation(self, src: str, tmp: str, model: str, overall, prefix: str = ""):
        """แปลงเป็น wav > เรียก separate.py (โปรเซสแยก กดหยุดได้)  คืน (ไฟล์ผลแต่ละส่วน, ไฟล์ต้นทางถ้ามีภาพ, ความยาว)
        overall(f) = รายงานส่วนที่ทำไปแล้ว 0..1  prefix = ข้อความนำหน้าสถานะ (คิว: "ไฟล์ 2/5 · ")
        กดหยุด = DownloadCancelled  ไม่สำเร็จ = ข้อผิดพลาดอื่น  (ผู้เรียกเป็นคนลบโฟลเดอร์ tmp)"""
        emit = self.events.put

        def say(text: str):
            emit(("status", prefix + text))

        overall(0.0)
        emit(("busy", None))
        emit(("stoppable", None))
        say(T("เตรียมไฟล์เสียง…"))
        no_win = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        wav = os.path.join(tmp, "input.wav")
        r = subprocess.run(
            [self.ffmpeg or "ffmpeg", "-hide_banner", "-y", "-i", src, "-vn", "-ac", "2", "-ar", "44100", wav],
            capture_output=True, creationflags=no_win,
        )
        err = r.stderr.decode("utf-8", "replace")
        if r.returncode or not os.path.exists(wav):
            last = err.strip().splitlines()[-1][:150] if err.strip() else ""
            raise RuntimeError(T("เปิดไฟล์เสียงไม่ได้ ") + last)
        # มีภาพจริง (ไม่นับรูปปกที่ฝังในไฟล์เพลง)
        video = src if re.search(r"Stream #[^\n]*: Video: (?![^\n]*attached pic)", err) else None
        m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
        dur = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0.0
        if self.cancel.is_set():
            raise yt_dlp.utils.DownloadCancelled()
        overall(0.03)
        MODEL_DIR.mkdir(exist_ok=True)
        env = os.environ | {"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "MELODROP_NPU_DIR": str(NPU_DIR)}
        proc = subprocess.Popen(
            [str(self.python_exe()), str(APP_DIR / "separate.py"), wav, tmp, "track", model, str(MODEL_DIR),
             self.eff_device(),
             ",".join((MODEL_EXTRAS.get(model, []) if self.eff_level() == "fine" else []) + self.eff_extras())],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, creationflags=no_win,
        )
        stage = {"name": "load", "step": (1, 1, "separate")}
        steps = {
            "separate": T("กำลังแยกเสียงร้องกับดนตรี"), "ensemble": T("กำลังแยกซ้ำด้วยโมเดลที่ 2"),
            "dereverb": T("กำลังลบเสียงก้อง"), "denoise": T("กำลังลบเสียงซ่า"),
            "karaoke": T("กำลังแยกเสียงประสาน"),
        }

        def step_text() -> str:
            i, n, key = stage["step"]
            what = T("กำลังดาวน์โหลดโมเดล AI (ครั้งแรกครั้งเดียว)") if stage["name"] == "model" \
                else steps.get(key, key)
            return what + (T(" (ขั้น {i}/{n})", i=i, n=n) if n > 1 else "")

        tail: list[str] = []

        def read_err():  # tqdm พิมพ์เปอร์เซ็นต์ทาง stderr
            buf = b""
            while True:
                chunk = proc.stderr.read1(4096)
                if not chunk:
                    break
                buf = (buf + chunk)[-4000:]
                text = buf.decode("utf-8", "replace")
                pcts = re.findall(r"(\d{1,3})%\|", text)
                if pcts and stage["name"] in ("model", "separate"):
                    pct = int(pcts[-1]) / 100
                    i, n, _key = stage["step"]
                    say(f"{step_text()}…  {pct * 100:.0f}%")
                    # หลายขั้น: หลอดเดียวไล่ตั้งแต่ขั้นแรกจนขั้นสุดท้าย (ตอนโหลดโมเดลแสดงเปอร์เซ็นต์ของการโหลด)
                    emit(("progress", pct if stage["name"] == "model" else (i - 1 + pct) / n))
                    if stage["name"] == "separate":
                        overall(0.03 + 0.97 * (i - 1 + pct) / n)
                tail[:] = [ln for ln in re.split(r"[\r\n]+", text) if ln.strip()][-3:]

        def watch_cancel():
            while proc.poll() is None:
                if self.cancel.wait(0.3):
                    proc.kill()
                    return

        threading.Thread(target=read_err, daemon=True).start()
        threading.Thread(target=watch_cancel, daemon=True).start()
        result, fail = None, None
        for raw in proc.stdout:
            kind, _, rest = raw.decode("utf-8", "replace").strip().partition(" ")
            if kind == "STEP":
                i, n, key = rest.split()
                stage["step"] = (int(i), int(n), key)
            elif kind == "STAGE":
                stage["name"] = rest
                emit(("busy", None))
                say({
                    "load": T("กำลังเปิดตัวแยกเสียง (AI)…"),
                    "model": T("กำลังเตรียมโมเดล AI… (ครั้งแรกต้องดาวน์โหลดโมเดล รอสักครู่)"),
                    "npu": T("กำลังเตรียม NPU… (ครั้งแรกราว 30 วินาที ครั้งต่อไปเร็ว)"),
                    "convert": T("กำลังเตรียมโมเดลสำหรับการ์ดจอ… (ครั้งแรกครั้งเดียว ราว 1 นาที)"),
                }.get(rest) or step_text() + "…")
            elif kind == "DONE":
                result = json.loads(rest)
            elif kind == "FAIL":
                fail = rest
        proc.wait()
        if self.cancel.is_set():
            raise yt_dlp.utils.DownloadCancelled()
        if not result or "vocals" not in result or "music" not in result:
            raise RuntimeError(fail or " ".join(tail)[-200:] or T("ตัวแยกเสียงหยุดทำงาน (รหัส {n})", n=proc.returncode))
        try:
            os.remove(wav)
        except OSError:
            pass
        return {k: f for k, f in result.items() if k in ("vocals", "backing", "music")}, video, dur

    # ---------- สถานะ ----------
    def set_status(self, text: str, color: str = MUTED):
        self.status.configure(text=text, fg=color)

    def set_busy(self, on: bool, fetching: bool = False):
        self.busy = on
        self.dl_prog = ""
        self.confirm_btn.configure(state="disabled" if on else "normal", text=T("กำลังอ่าน…") if on and fetching else T("ยืนยัน"))
        self.refresh_action()
        self.local_btn.configure(state="disabled" if on else "normal")
        self.local_clear.configure(state="disabled" if on else "normal")
        self.stop_btn.configure(state="normal" if on and not fetching else "disabled")

    def end_bar(self):
        self.bar.stop()
        self.bar.configure(mode="determinate")

    def pump(self):
        # รวบเหตุการณ์ที่ค้าง: ความคืบหน้า/ข้อความเอาแค่ค่าล่าสุด ไม่วาดซ้ำทีละอัน
        latest: dict[str, object] = {}
        try:
            while True:
                kind, val = self.events.get_nowait()
                if kind in ("progress", "status", "button"):
                    latest[kind] = val
                    continue
                if kind == "overall":
                    if self.job_pct is not None:
                        self.job_pct = max(self.job_pct, min(int(val * 100), 99))
                        self.refresh_action()
                    continue
                if kind == "item":  # ผลของคลิปในเพลย์ลิสต์: ระบายสีแถว
                    i, state = val
                    self.item_state[i] = state
                    if not state:
                        del self.item_state[i]
                    if i in self.item_rows:
                        self.paint_item(i, i in self.pl_available())
                    continue
                if kind == "busy":
                    latest.pop("progress", None)
                    self.bar.configure(mode="indeterminate")
                    self.bar.start()
                elif kind == "info":
                    self.end_bar()
                    self.bar.set(0)
                    self.set_busy(False)
                    self.info_time = time.monotonic()
                    self.show_info(*val)
                elif kind == "choose":
                    self.end_bar()
                    self.bar.set(0)
                    self.set_busy(False)
                    self.choose = val
                    pl = val[2]
                    n = len([e for e in pl.get("entries") or [] if e])
                    self.choose_lbl.configure(text=T("{title}  ·  {n} คลิป", title=pl.get("title") or "", n=n))
                    self.info_url = ""
                    if self.page_key not in ("download", "separate"):
                        self.set_mode(self.mode)
                    self.layout()
                    self.refresh_action()
                    self.set_status(T("จะโหลดคลิปเดียว หรือทั้งเพลย์ลิสต์?"))
                elif kind == "fetch_error":
                    self.end_bar()
                    self.bar.set(0)
                    self.set_busy(False)
                    self.set_status(T("✘ อ่านลิงก์ไม่ได้: ") + val[:200], BAD)
                elif kind == "stoppable":
                    self.stop_btn.configure(state="normal")
                elif kind == "latest":
                    yt, app_info, ok, manual = val
                    self.latest = yt or self.latest
                    self.app_latest = app_info or self.app_latest
                    if manual:
                        self.checking = False
                        self.check_state = "ok" if ok else "fail"
                    elif ok and (self.app_update() or self.has_update()):
                        self.check_state = "ok"
                    self.paint_update()
                elif kind == "restart":  # แทนโค้ดแล้ว: เปิดโปรแกรมใหม่ (รุ่นใหม่) แล้วปิดตัวนี้
                    self.end_bar()
                    try:
                        subprocess.Popen([str(APP_DIR.parent / "Melodrop.exe")], close_fds=True)
                    except OSError:
                        self.set_busy(False)
                        self.set_status(T("✔ อัปเดตแล้ว เปิดโปรแกรมใหม่เพื่อใช้รุ่นใหม่"), GOOD)
                    else:
                        self.after(300, self.destroy)
                elif kind == "run_setup":  # เปิดตัวติดตั้งรุ่นใหม่ แล้วปิดโปรแกรมให้ติดตั้งทับได้
                    try:
                        subprocess.Popen([val, "/SP-"], close_fds=True)
                    except OSError as e:
                        self.end_bar()
                        self.set_busy(False)
                        self.set_status(T("✘ อัปเดตไม่สำเร็จ: ") + str(e)[:200], BAD)
                    else:
                        self.after(300, self.destroy)
                elif kind == "updated":
                    self.updated = True
                    self.paint_update()
                elif kind == "addon":
                    key, frac = val
                    r = getattr(self, "addon_rows", {}).get(key)
                    if r:
                        r["bar"].set(frac)
                        r["pct"].configure(text=f"{frac * 100:.0f}%")
                elif kind == "addon_done":
                    self.pack_ok = full_ready()
                    self.rebuild()  # ตัวเลือกใหม่ (โมเดล/ระดับ/ติ๊ก) โผล่ขึ้นมา ส่วนเสริมที่โหลดแล้วหายจากรายการ
                    self.save_cfg()  # NPU: เลือกใช้ NPU ให้เลย
                elif kind == "addon_fail":
                    for r in getattr(self, "addon_rows", {}).values():
                        r["prog"].pack_forget()
                        r["btn"].configure(state="normal", fg_color=ACCENT)
                        r["btn"].pack()
                elif kind == "queue":  # สถานะของไฟล์ในคิวแยกเสียง
                    self.queue_state[val[0]] = val[1]
                    self.paint_queue()
                elif kind == "queue_done":  # จบคิว: ไฟล์ที่เสร็จแล้วออกจากรายการ (ที่ไม่สำเร็จ/ยังไม่ได้ทำ ค้างไว้ให้กดใหม่)
                    self.sep_files = [f for f in self.sep_files if f not in val]
                    self.queue_state = {f: st for f, st in self.queue_state.items() if st == "fail"}
                    self.paint_local()
                    self.layout()
                elif kind == "separated":
                    base, files, pcm, peaks, dur, tmp, video = val
                    try:
                        Player(self, base, files, pcm, peaks, dur, tmp, video)
                    except Exception as e:
                        shutil.rmtree(tmp, ignore_errors=True)
                        self.set_status(T("เปิดหน้าต่างฟังไม่ได้: {e}", e=e), BAD)
                elif kind == "thumb":
                    self.thumb_img = val
                    self.thumb = ctk.CTkImage(light_image=val, dark_image=val, size=(160, 90))
                    self.thumb_lbl.configure(image=self.thumb)
                elif kind == "finish":
                    latest.clear()
                    self.job_pct = None
                    self.end_bar()
                    self.bar.set(1 if val[1] == GOOD else 0)
                    self.set_busy(False)
                    self.set_status(*val)
                    if self.page_key == "files":
                        self.refresh_files()
        except queue.Empty:
            pass
        if "progress" in latest:
            if self.bar.cget("mode") != "determinate":
                self.end_bar()
            self.bar.set(latest["progress"])
        if "status" in latest:
            self.set_status(latest["status"])
        if "button" in latest and self.busy and latest["button"] != self.dl_prog:
            self.dl_prog = latest["button"]
            self.refresh_action()
        self.after(100, self.pump)


def main():
    # เลือกธีมจากบรรทัดคำสั่งได้: downloader.pyw --theme daylight
    theme = sys.argv[sys.argv.index("--theme") + 1] if "--theme" in sys.argv[:-1] else None
    App(theme).mainloop()


if __name__ == "__main__":
    main()
