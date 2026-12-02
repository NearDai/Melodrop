@echo off
chcp 65001 >nul
rem อัปเดตตัวโหลดจาก YouTube (ใช้เมื่อโหลดจาก YouTube ไม่ได้ เพราะ YouTube เปลี่ยนระบบบ่อย)
set "PYTHONHOME=%~dp0python"
set PYTHONNOUSERSITE=1
set PYTHONPATH=
echo กำลังอัปเดต yt-dlp ...
"%~dp0python\python.exe" -m pip install -U --no-warn-script-location --disable-pip-version-check yt-dlp yt-dlp-ejs
echo.
echo เสร็จแล้ว ปิดหน้าต่างนี้ แล้วเปิดโปรแกรมใหม่
pause
