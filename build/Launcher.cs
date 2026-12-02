// ตัวเปิดโปรแกรม: เรียก python\pythonw.exe app\downloader.pyw จากโฟลเดอร์เดียวกัน (ย้ายโฟลเดอร์ไปไหนก็ได้)
using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

[assembly: System.Reflection.AssemblyTitle("Melodrop")]
[assembly: System.Reflection.AssemblyProduct("Melodrop")]

class Launcher
{
    [STAThread]
    static void Main()
    {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string pyDir = Path.Combine(root, "python");
        string pyw = Path.Combine(pyDir, "pythonw.exe");
        string appDir = Path.Combine(root, "app");
        string script = Path.Combine(appDir, "downloader.pyw");
        if (!File.Exists(pyw) || !File.Exists(script))
        {
            MessageBox.Show("ไฟล์โปรแกรมไม่ครบ\nให้แตกไฟล์ zip ออกมาทั้งโฟลเดอร์ก่อน แล้วเปิดจากในโฟลเดอร์นั้น",
                            "Melodrop", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return;
        }
        var info = new ProcessStartInfo(pyw, "\"" + script + "\"");
        info.UseShellExecute = false;
        info.WorkingDirectory = appDir;
        // ใช้เฉพาะ Python และไลบรารีในโฟลเดอร์นี้ ไม่ปนกับ Python ที่อาจติดตั้งไว้ในเครื่อง
        info.EnvironmentVariables["PYTHONHOME"] = pyDir;
        info.EnvironmentVariables["PYTHONNOUSERSITE"] = "1";
        info.EnvironmentVariables.Remove("PYTHONPATH");
        try
        {
            Process.Start(info);
        }
        catch (Exception e)
        {
            MessageBox.Show("เปิดโปรแกรมไม่ได้: " + e.Message, "Melodrop",
                            MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
