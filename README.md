# Melodrop

โปรแกรม Windows สำหรับโหลดคลิปและเพลงจาก YouTube และแยกเสียงร้องกับดนตรีด้วย AI

*A Windows app to download YouTube videos/music and split vocals from music with AI.*

## ทำอะไรได้บ้าง

- โหลดคลิปเป็น MP4 (เลือกความชัดได้) หรือเสียงเป็น MP3 / M4A รองรับเพลย์ลิสต์
- ตัดเฉพาะช่วงเวลาได้ละเอียดถึงมิลลิวินาที เลือกจากบทในคลิปได้
- แยกเสียงร้องกับดนตรีด้วย AI จากลิงก์ YouTube หรือไฟล์ในเครื่อง (ลากไฟล์มาวางได้)
- เลือก/ลากมาหลายไฟล์ได้: แยกต่อคิวทีละไฟล์ แล้วบันทึกทุกส่วนเป็น MP3 / WAV / FLAC ให้เลย
- หน้าฟังผล: เล่นทุกส่วนพร้อมกัน ปรับความดังแยกกัน (ต้นฉบับ / เสียงร้อง / ดนตรี / ร้องตาม / คาราโอเกะ)
  ปรับคีย์ (ขึ้น/ลงทีละครึ่งเสียง) และความเร็วเพลง เลือกช่วงที่จะเอา แล้วบันทึกเป็น MP3 / WAV / FLAC
- ส่วนเสริมโหลดเพิ่มในโปรแกรม: โมเดลแม่นยำ, ระดับละเอียด (ลบเสียงก้อง/เสียงซ่า), แยกเสียงประสาน
- 8 ธีมสี, ภาษาไทย / English

## ติดตั้ง (สำหรับผู้ใช้)

โหลด `Melodrop-Setup.exe` จากหน้า **Releases** แล้วติดตั้ง (ราว 160 MB ไม่ต้องใช้สิทธิ์แอดมิน)

- ติดตั้งเสร็จใช้โหมดแยกเสียง "เร็ว" ได้ทันที ใช้การ์ดจอได้ทุกยี่ห้อผ่าน DirectML ไม่มีก็ใช้ CPU
- โหมดอื่นกด "ดาวน์โหลด" ในส่วนเสริมของหน้าแยกเสียง ครั้งแรกจะโหลดชุด AI (PyTorch)
  ราว 2.1 GB สำหรับการ์ด NVIDIA หรือราว 300 MB แบบ CPU

ต้องการ Windows 10/11 64 บิต

## รันจากโค้ด (สำหรับพัฒนา)

ต้องมี Python 3.12

```bat
setup.bat        :: ไลบรารีหลัก + ffmpeg
setup-ai.bat     :: ชุด AI (PyTorch, audio-separator) ถ้าจะใช้โหมดแม่นยำ/ละเอียด
pythonw downloader.pyw
```

โมเดลถูกโหลดเองลงโฟลเดอร์ `models/` ตอนใช้ครั้งแรก

| ไฟล์ | หน้าที่ |
|---|---|
| `downloader.pyw` | ตัวโปรแกรม (หน้าตา, โหลด YouTube, หน้าฟังผล, คำแปลภาษาอังกฤษใน `EN`) |
| `separate.py` | ขั้นตอนแยกเสียง (เรียกเป็นโปรเซสแยก) และโหลดโมเดลส่วนเสริม |
| `mdx_onnx.py` | ตัวรันโมเดลโหมดเร็วด้วย onnxruntime ไม่ต้องใช้ PyTorch |
| `ai_pack.json` | รายชื่อไลบรารี (ระบุรุ่น) ที่ปุ่มส่วนเสริมใช้ติดตั้งชุด AI |

## สร้างตัวติดตั้ง

ต้องมี [Inno Setup 6](https://jrsoftware.org/isinfo.php) และ node.js ในเครื่องที่สร้าง

```bat
cd build
python build_setup.py      :: ได้ E:\DAI\Melodrop-Setup\Melodrop-Setup.exe
```

`build_portable.py` (คู่กับ `deps.py`) สร้างแบบโฟลเดอร์รวมทุกอย่างพร้อมโมเดล สำหรับใช้ตอนไม่มีอินเทอร์เน็ต

## ขอบคุณ

[yt-dlp](https://github.com/yt-dlp/yt-dlp) · [FFmpeg](https://ffmpeg.org) ·
[python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator) ·
[Ultimate Vocal Remover](https://github.com/Anjok07/ultimatevocalremovergui) ·
โมเดลโดย Kimberley Jensen, anvuew, aufr33, viperx และ UVR

## สัญญาอนุญาต

โค้ดของ Melodrop ใช้ [MIT License](LICENSE)
ตัวติดตั้งมีโปรแกรมและไลบรารีของผู้อื่นติดไปด้วย (FFmpeg, Node.js, Python ฯลฯ) ดูรายละเอียดใน [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
