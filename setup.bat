@echo off
chcp 65001 >nul
echo ติดตั้ง/อัปเดต yt-dlp, ffmpeg และชุดหน้าตาโปรแกรม ...
python -m pip install --user -U "yt-dlp[default]" imageio-ffmpeg customtkinter pillow tkinterdnd2
if exist "%~dp0bin\ffmpeg.exe" del "%~dp0bin\ffmpeg.exe"
echo.
echo เสร็จแล้ว ดับเบิลคลิก downloader.pyw เพื่อเปิดโปรแกรม
pause
