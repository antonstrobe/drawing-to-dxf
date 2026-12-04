using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;

[assembly: AssemblyTitle("Чертёж в DXF Portable")]
[assembly: AssemblyProduct("Drawing to DXF")]
[assembly: AssemblyCompany("okronoom")]
[assembly: AssemblyVersion("1.4.0.0")]
[assembly: AssemblyFileVersion("1.4.0.0")]

internal static class Portable
{
    private sealed class Startup : Form
    {
        private readonly Label text = new Label();
        private readonly ProgressBar bar = new ProgressBar();
        private readonly Stopwatch timer = Stopwatch.StartNew();

        internal Startup()
        {
            Text = "Чертёж в DXF";
            BackColor = Color.FromArgb(17, 23, 29);
            ForeColor = Color.White;
            StartPosition = FormStartPosition.CenterScreen;
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = false;
            ClientSize = new Size(420, 90);
            text.SetBounds(18, 14, 380, 26);
            text.Text = "Проверка содержимого EXE";
            bar.SetBounds(18, 50, 384, 15);
            Controls.Add(text);
            Controls.Add(bar);
            Show();
            Application.DoEvents();
        }

        internal void Report(string message, int percent)
        {
            if (timer.ElapsedMilliseconds < 120) return;
            timer.Restart();
            Application.DoEvents();
            if (IsDisposed) throw new OperationCanceledException();
            text.Text = message;
            bar.Value = Math.Min(100, Math.Max(0, percent));
        }
    }

    private static void Extract(string executable, string destination, Startup startup)
    {
        using (var file = File.OpenRead(executable))
        using (var sha = SHA256.Create())
        {
            file.Position = Payload.Offset;
            byte[] buffer = new byte[1024 * 1024];
            long remaining = Payload.Length;
            while (remaining > 0)
            {
                int count = file.Read(buffer, 0, (int)Math.Min(buffer.Length, remaining));
                if (count == 0) throw new EndOfStreamException("Загрузка EXE не завершена.");
                sha.TransformBlock(buffer, 0, count, buffer, 0);
                remaining -= count;
                startup.Report("Проверка содержимого EXE", (int)(100 * (Payload.Length - remaining) / Payload.Length));
            }
            sha.TransformFinalBlock(buffer, 0, 0);
            string hash = BitConverter.ToString(sha.Hash).Replace("-", "");
            if (!hash.Equals(Payload.Hash, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("Содержимое EXE повреждено. Скачайте файл повторно.");
            file.Position = 0;
            using (var zip = new ZipArchive(file, ZipArchiveMode.Read))
            {
                long expanded = 0, total = 0;
                foreach (var entry in zip.Entries) total += entry.Length;
                foreach (var entry in zip.Entries)
                {
                    string path = Path.GetFullPath(Path.Combine(destination, entry.FullName));
                    if (!path.StartsWith(destination + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                        throw new InvalidDataException("Недопустимый путь в архиве.");
                    Directory.CreateDirectory(Path.GetDirectoryName(path));
                    using (var input = entry.Open())
                    using (var output = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                        input.CopyTo(output);
                    expanded += entry.Length;
                    startup.Report("Подготовка приложения", (int)(100 * expanded / Math.Max(1L, total)));
                }
            }
        }
    }

    [STAThread]
    private static int Main()
    {
        string run = null;
        try
        {
            AppContext.SetSwitch("Switch.System.IO.UseLegacyPathHandling", false);
            AppContext.SetSwitch("Switch.System.IO.BlockLongPaths", false);
            string exe = Assembly.GetExecutingAssembly().Location;
            string folder = Path.GetDirectoryName(exe);
            string data = Path.Combine(folder, "DrawingToDXF-data");
            Directory.CreateDirectory(data);
            run = Path.Combine(data, "session-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(run);
            using (var startup = new Startup()) Extract(exe, run, startup);
            var options = new ProcessStartInfo(Path.Combine(run, @"python\python.exe"), "-B -X utf8 launcher.py");
            options.WorkingDirectory = run;
            options.UseShellExecute = false;
            options.CreateNoWindow = true;
            options.RedirectStandardError = true;
            options.StandardErrorEncoding = Encoding.UTF8;
            options.EnvironmentVariables.Remove("PYTHONHOME");
            options.EnvironmentVariables.Remove("PYTHONPATH");
            options.EnvironmentVariables["DRAWING_DXF_DATA"] = data;
            string models = Environment.GetEnvironmentVariable("OLLAMA_MODELS");
            if (String.IsNullOrWhiteSpace(models))
            {
                string projectModels = Path.Combine(folder, @"runtime\models");
                models = Directory.Exists(Path.Combine(projectModels, "manifests")) ? projectModels : Path.Combine(data, "models");
            }
            options.EnvironmentVariables["OLLAMA_MODELS"] = Path.GetFullPath(models);
            using (var process = Process.Start(options))
            {
                string error = process.StandardError.ReadToEnd();
                process.WaitForExit();
                if (process.ExitCode != 0) throw new ApplicationException(error.Trim());
            }
            return 0;
        }
        catch (OperationCanceledException) { return 0; }
        catch (Exception error)
        {
            MessageBox.Show(error.Message, "Чертёж в DXF", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        finally
        {
            if (run != null && Directory.Exists(run))
            {
                try { Directory.Delete(run, true); } catch (IOException) { }
                catch (UnauthorizedAccessException) { }
            }
        }
    }
}
