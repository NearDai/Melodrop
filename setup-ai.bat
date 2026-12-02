@echo off
chcp 65001 >nul
echo ติดตั้งตัวแยกเสียงร้อง/ดนตรี (AI) ... ไฟล์ใหญ่ราว 3 GB ใช้เวลาสักพัก
echo.
nvidia-smi >nul 2>&1
if %errorlevel%==0 (
  echo พบการ์ดจอ NVIDIA: ติดตั้งแบบใช้การ์ดจอ ^(เร็ว^)
  python -m pip install --user -U --timeout 120 --retries 10 torch --index-url https://download.pytorch.org/whl/cu130
) else (
  echo ไม่พบการ์ดจอ NVIDIA: ติดตั้งแบบใช้ CPU ^(ช้ากว่า^)
  python -m pip install --user -U torch --index-url https://download.pytorch.org/whl/cpu
)
python -m pip install --user -U audio-separator onnxruntime pygame audioread
echo.
echo เสร็จแล้ว ปิดหน้าต่างนี้ แล้วเปิดโปรแกรม Melodrop ใหม่
pause
