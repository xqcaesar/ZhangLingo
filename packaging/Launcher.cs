using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("ZhangLingo")]
[assembly: AssemblyProduct("ZhangLingo")]
[assembly: AssemblyVersion("16.1.0.0")]
[assembly: AssemblyFileVersion("16.1.0.0")]

internal static class Launcher
{
    [STAThread]
    private static int Main(string[] args)
    {
        string folder = AppDomain.CurrentDomain.BaseDirectory;
        string app = Path.Combine(folder, "app");
        string python = Path.Combine(folder, "runtime", "pythonw.exe");
        string entry = Path.Combine(app, "open.pyw");
        try
        {
            if (!File.Exists(python) || !File.Exists(entry) || !File.Exists(Path.Combine(app, "server.py")))
                throw new FileNotFoundException("请先解压整个 ZIP 文件，保留 app 和 runtime 两个文件夹。");
            string data = Path.Combine(app, "data");
            Directory.CreateDirectory(data);
            using (new FileStream(Path.Combine(data, Path.GetRandomFileName()), FileMode.CreateNew,
                FileAccess.Write, FileShare.None, 1, FileOptions.DeleteOnClose)) {}
            string arguments = "\"" + entry + "\"";
            if (args.Length == 1 && args[0] == "--monitor")
                arguments += " --monitor";
            using (Process child = Process.Start(new ProcessStartInfo(python, arguments) {
                WorkingDirectory = app, UseShellExecute = false, CreateNoWindow = true
            }))
            {
                return child == null ? 1 : 0;
            }
        }
        catch (Exception error)
        {
            MessageBox.Show("无法启动 ZhangLingo。请将文件夹完整解压到有写入权限的位置，再重新打开。\n\n" +
                error.Message, "ZhangLingo", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return 1;
        }
    }
}
