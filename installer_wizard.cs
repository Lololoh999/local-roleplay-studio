// Native Windows Setup Wizard for Local Roleplay Studio (no %TEMP% extraction needed).
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

namespace LocalRoleplayStudioSetup
{
    internal static class Program
    {
        [STAThread]
        private static void Main()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new SetupForm());
        }
    }

    internal sealed class PillButton : Control
    {
        private bool _hover;
        private bool _pressed;
        public bool IsPrimaryGlow { get; set; }

        public PillButton()
        {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw | ControlStyles.UserPaint | ControlStyles.SupportsTransparentBackColor, true);
            BackColor = Color.Transparent;
            Cursor = Cursors.Hand;
            Font = new Font("Segoe UI", 9.5f, FontStyle.Bold);
        }

        protected override void OnMouseEnter(EventArgs e) { _hover = true; Invalidate(); base.OnMouseEnter(e); }
        protected override void OnMouseLeave(EventArgs e) { _hover = false; _pressed = false; Invalidate(); base.OnMouseLeave(e); }
        protected override void OnMouseDown(MouseEventArgs e) { if (e.Button == MouseButtons.Left) { _pressed = true; Invalidate(); } base.OnMouseDown(e); }
        protected override void OnMouseUp(MouseEventArgs e) { _pressed = false; Invalidate(); base.OnMouseUp(e); }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            int pad = IsPrimaryGlow ? 4 : 1;
            RectangleF rect = new RectangleF(pad, pad, Width - pad * 2 - 1, Height - pad * 2 - 1);
            if (rect.Width <= 4 || rect.Height <= 4) return;

            float radius = rect.Height;
            using (GraphicsPath path = RoundedRect(rect, radius))
            {
                if (IsPrimaryGlow)
                {
                    if (Enabled)
                    {
                        using (GraphicsPath glowPath = RoundedRect(new RectangleF(pad - 2, pad - 2, rect.Width + 4, rect.Height + 4), radius + 4))
                        using (var glowBrush = new SolidBrush(Color.FromArgb(_hover ? 72 : 44, 142, 210, 255)))
                        {
                            g.FillPath(glowBrush, glowPath);
                        }
                    }

                    Color topCol = !Enabled ? Color.FromArgb(46, 62, 72) : (_hover ? Color.FromArgb(236, 248, 255) : Color.FromArgb(222, 242, 255));
                    Color botCol = !Enabled ? Color.FromArgb(34, 48, 56) : (_pressed ? Color.FromArgb(132, 194, 248) : Color.FromArgb(152, 209, 255));
                    using (var grad = new LinearGradientBrush(rect, topCol, botCol, LinearGradientMode.Vertical))
                    using (var pen = new Pen(Enabled ? Color.FromArgb(225, 255, 255, 255) : Color.FromArgb(70, 255, 255, 255), 1.2f))
                    {
                        g.FillPath(grad, path);
                        g.DrawPath(pen, path);
                    }
                    TextRenderer.DrawText(
                        g,
                        Text,
                        Font,
                        Rectangle.Round(rect),
                        Enabled ? Color.FromArgb(8, 19, 29) : Color.FromArgb(130, 148, 160),
                        TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis
                    );
                }
                else
                {
                    Color fill = _hover && Enabled ? Color.FromArgb(34, 52, 43) : Color.FromArgb(22, 34, 28);
                    Color edge = _hover && Enabled ? Color.FromArgb(95, 208, 152) : Color.FromArgb(52, 78, 65);
                    using (var brush = new SolidBrush(fill))
                    using (var pen = new Pen(edge, 1f))
                    {
                        g.FillPath(brush, path);
                        g.DrawPath(pen, path);
                    }
                    TextRenderer.DrawText(
                        g,
                        Text,
                        new Font("Segoe UI", 9f, FontStyle.Regular),
                        Rectangle.Round(rect),
                        Enabled ? Color.FromArgb(232, 246, 238) : Color.FromArgb(110, 130, 120),
                        TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis
                    );
                }
            }
        }

        private static GraphicsPath RoundedRect(RectangleF bounds, float diameter)
        {
            var path = new GraphicsPath();
            float d = Math.Min(diameter, Math.Min(bounds.Width, bounds.Height));
            var arc = new RectangleF(bounds.Location, new SizeF(d, d));
            path.AddArc(arc, 180, 90);
            arc.X = bounds.Right - d;
            path.AddArc(arc, 270, 90);
            arc.Y = bounds.Bottom - d;
            path.AddArc(arc, 0, 90);
            arc.X = bounds.Left;
            path.AddArc(arc, 90, 90);
            path.CloseFigure();
            return path;
        }
    }

    internal sealed class SetupForm : Form
    {
        private const string AppName = "Local Roleplay Studio";
        private const string AppVersion = "0.9.1";
        private const string ExeName = "LocalRoleplayLauncher.exe";
        private const string RegKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\LocalRoleplayStudio";

        private string _lang = "ru";
        private bool _installing;

        private readonly Label _titleLbl = new Label();
        private readonly Label _subLbl = new Label();
        private readonly ComboBox _langBox = new ComboBox();
        private readonly Label _dirLbl = new Label();
        private readonly TextBox _dirBox = new TextBox();
        private readonly PillButton _browseBtn = new PillButton();
        private readonly PillButton _profileDirBtn = new PillButton();
        private readonly Label _gpuLbl = new Label();
        private readonly ComboBox _gpuBox = new ComboBox();
        private readonly CheckBox _desktopCb = new CheckBox();
        private readonly CheckBox _startMenuCb = new CheckBox();
        private readonly CheckBox _launchCb = new CheckBox();
        private readonly Label _noteLbl = new Label();
        private readonly Label _statusLbl = new Label();
        private readonly ProgressBar _progress = new ProgressBar();
        private readonly PillButton _closeBtn = new PillButton();
        private readonly PillButton _installBtn = new PillButton { IsPrimaryGlow = true };

        private static readonly Color BgDark = Color.FromArgb(6, 10, 8);
        private static readonly Color CardBg = Color.FromArgb(14, 21, 18);
        private static readonly Color InputBg = Color.FromArgb(10, 15, 13);
        private static readonly Color Accent = Color.FromArgb(52, 211, 153);
        private static readonly Color TextMain = Color.FromArgb(240, 250, 245);
        private static readonly Color TextMuted = Color.FromArgb(140, 168, 154);

        public SetupForm()
        {
            Text = "Local Roleplay Studio Setup";
            ClientSize = new Size(660, 540);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            BackColor = BgDark;
            ForeColor = TextMain;
            Font = new Font("Segoe UI", 9.5f);
            StartPosition = FormStartPosition.CenterScreen;

            BuildUi();
            ApplyLang();
        }

        private string Tr(string key)
        {
            bool ru = _lang == "ru";
            switch (key)
            {
                case "title": return ru ? "Установка Local Roleplay Studio" : "Local Roleplay Studio Setup";
                case "sub": return ru ? "Локальный ролевой чат с персонажами и генерацией сцен" : "Local character roleplay chat with scene generation";
                case "dir": return ru ? "Папка установки" : "Install folder";
                case "browse": return ru ? "Обзор..." : "Browse...";
                case "profile_btn": return ru ? "В профиль" : "User folder";
                case "gpu": return ru ? "Режим GPU (движки KoboldCpp и llama.cpp)" : "GPU backend (KoboldCpp & llama.cpp)";
                case "desktop": return ru ? "Создать ярлык на Рабочем столе" : "Create Desktop shortcut";
                case "startmenu": return ru ? "Добавить в меню Пуск" : "Create Start Menu shortcut";
                case "launch": return ru ? "Запустить после установки (скачает Python и движки при первом старте)" : "Launch after install (downloads Python & engines on first run)";
                case "note": return ru
                    ? "После запуска выберите GGUF-модели на вкладке «Модели» или укажите свои в «Настройках». Если доступ к AppData\\Local ограничен защитой ПК (например ABA), нажмите «В профиль»."
                    : "After launch, browse GGUF models in Models or point to local files in Settings. If AppData\\Local is protected by endpoint rules, click User folder.";
                case "ready": return ru ? "Готово к установке." : "Ready to install.";
                case "install": return ru ? "Установить" : "Install";
                case "installing": return ru ? "Установка..." : "Installing...";
                case "close": return ru ? "Закрыть" : "Close";
                case "cfg": return ru ? "Настройка config.json и деинсталлятора..." : "Configuring config.json and uninstaller...";
                case "links": return ru ? "Создание ярлыков..." : "Creating shortcuts...";
                case "done": return ru ? "Установка завершена!" : "Installation complete!";
                case "err_title": return ru ? "Ошибка установки" : "Installation error";
                case "err_access_hint": return ru
                    ? "\n\nНет доступа на запись в выбранную папку (часто из-за прав Windows или монитора доступа вроде ABA к AppData\\Local).\nНажмите «В профиль» или выберите другую папку (например D:\\LocalRoleplayStudio)."
                    : "\n\nWrite access was denied (often caused by Windows permissions or file access monitor rules on AppData\\Local).\nClick 'User folder' or pick another writable folder.";
                default: return key;
            }
        }

        private void BuildUi()
        {
            var dot = new Label
            {
                Text = "●",
                ForeColor = Accent,
                Font = new Font("Segoe UI", 16f, FontStyle.Bold),
                Location = new Point(22, 18),
                AutoSize = true
            };
            Controls.Add(dot);

            _titleLbl.Font = new Font("Segoe UI", 15f, FontStyle.Bold);
            _titleLbl.ForeColor = TextMain;
            _titleLbl.Location = new Point(48, 17);
            _titleLbl.Size = new Size(500, 30);
            Controls.Add(_titleLbl);

            _subLbl.ForeColor = TextMuted;
            _subLbl.Location = new Point(50, 48);
            _subLbl.Size = new Size(500, 20);
            Controls.Add(_subLbl);

            _langBox.DropDownStyle = ComboBoxStyle.DropDownList;
            _langBox.Items.AddRange(new object[] { "ru", "en" });
            _langBox.SelectedItem = "ru";
            _langBox.BackColor = InputBg;
            _langBox.ForeColor = TextMain;
            _langBox.FlatStyle = FlatStyle.Flat;
            _langBox.Location = new Point(574, 20);
            _langBox.Size = new Size(64, 26);
            _langBox.SelectedIndexChanged += (s, e) =>
            {
                _lang = _langBox.SelectedItem as string ?? "ru";
                ApplyLang();
            };
            Controls.Add(_langBox);

            var card = new Panel
            {
                BackColor = CardBg,
                Location = new Point(22, 82),
                Size = new Size(616, 344)
            };
            card.Paint += (s, e) =>
            {
                using (var pen = new Pen(Color.FromArgb(30, 50, 42), 1))
                    e.Graphics.DrawRectangle(pen, 0, 0, card.Width - 1, card.Height - 1);
            };
            Controls.Add(card);

            _dirLbl.Font = new Font("Segoe UI", 9.5f, FontStyle.Bold);
            _dirLbl.Location = new Point(16, 16);
            _dirLbl.Size = new Size(400, 20);
            card.Controls.Add(_dirLbl);

            string localApp = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            _dirBox.Text = Path.Combine(localApp, "LocalRoleplayStudio");
            _dirBox.BackColor = InputBg;
            _dirBox.ForeColor = TextMain;
            _dirBox.BorderStyle = BorderStyle.FixedSingle;
            _dirBox.Location = new Point(16, 40);
            _dirBox.Size = new Size(388, 26);
            card.Controls.Add(_dirBox);

            _browseBtn.Location = new Point(412, 37);
            _browseBtn.Size = new Size(92, 31);
            _browseBtn.Click += (s, e) =>
            {
                using (var dlg = new FolderBrowserDialog())
                {
                    dlg.SelectedPath = _dirBox.Text;
                    if (dlg.ShowDialog(this) == DialogResult.OK)
                        _dirBox.Text = dlg.SelectedPath;
                }
            };
            card.Controls.Add(_browseBtn);

            _profileDirBtn.Location = new Point(510, 37);
            _profileDirBtn.Size = new Size(90, 31);
            _profileDirBtn.Click += (s, e) =>
            {
                string prof = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
                _dirBox.Text = Path.Combine(prof, "LocalRoleplayStudio");
            };
            card.Controls.Add(_profileDirBtn);

            _gpuLbl.Font = new Font("Segoe UI", 9.5f, FontStyle.Bold);
            _gpuLbl.Location = new Point(16, 84);
            _gpuLbl.Size = new Size(580, 20);
            card.Controls.Add(_gpuLbl);

            _gpuBox.DropDownStyle = ComboBoxStyle.DropDownList;
            _gpuBox.BackColor = InputBg;
            _gpuBox.ForeColor = TextMain;
            _gpuBox.FlatStyle = FlatStyle.Flat;
            _gpuBox.Location = new Point(16, 108);
            _gpuBox.Size = new Size(584, 28);
            card.Controls.Add(_gpuBox);

            _desktopCb.Checked = true;
            _desktopCb.ForeColor = TextMain;
            _desktopCb.Location = new Point(16, 152);
            _desktopCb.Size = new Size(580, 24);
            card.Controls.Add(_desktopCb);

            _startMenuCb.Checked = true;
            _startMenuCb.ForeColor = TextMain;
            _startMenuCb.Location = new Point(16, 180);
            _startMenuCb.Size = new Size(580, 24);
            card.Controls.Add(_startMenuCb);

            _launchCb.Checked = true;
            _launchCb.ForeColor = TextMain;
            _launchCb.Location = new Point(16, 208);
            _launchCb.Size = new Size(580, 24);
            card.Controls.Add(_launchCb);

            _noteLbl.ForeColor = TextMuted;
            _noteLbl.Location = new Point(16, 248);
            _noteLbl.Size = new Size(584, 78);
            card.Controls.Add(_noteLbl);

            _statusLbl.ForeColor = TextMuted;
            _statusLbl.Location = new Point(22, 438);
            _statusLbl.Size = new Size(616, 20);
            Controls.Add(_statusLbl);

            _progress.Location = new Point(22, 462);
            _progress.Size = new Size(616, 10);
            _progress.Minimum = 0;
            _progress.Maximum = 1000;
            Controls.Add(_progress);

            _closeBtn.Location = new Point(372, 484);
            _closeBtn.Size = new Size(116, 38);
            _closeBtn.Click += (s, e) => Close();
            Controls.Add(_closeBtn);

            _installBtn.Location = new Point(496, 482);
            _installBtn.Size = new Size(144, 42);
            _installBtn.Click += (s, e) => StartInstall();
            Controls.Add(_installBtn);
        }

        private void ApplyLang()
        {
            Text = Tr("title");
            _titleLbl.Text = Tr("title");
            _subLbl.Text = Tr("sub");
            _dirLbl.Text = Tr("dir");
            _browseBtn.Text = Tr("browse");
            _profileDirBtn.Text = Tr("profile_btn");
            _gpuLbl.Text = Tr("gpu");
            _desktopCb.Text = Tr("desktop");
            _startMenuCb.Text = Tr("startmenu");
            _launchCb.Text = Tr("launch");
            _noteLbl.Text = Tr("note");
            _closeBtn.Text = Tr("close");
            if (!_installing)
            {
                _installBtn.Text = Tr("install");
                _statusLbl.Text = Tr("ready");
            }

            int prevIdx = _gpuBox.SelectedIndex;
            _gpuBox.Items.Clear();
            if (_lang == "ru")
            {
                _gpuBox.Items.AddRange(new object[]
                {
                    "auto — определить автоматически (RTX CUDA / AMD Vulkan / CPU)",
                    "cuda — NVIDIA GeForce RTX (CUDA 12.4)",
                    "vulkan — AMD Radeon / Intel Arc (Vulkan)",
                    "cpu — только процессор (без GPU)"
                });
            }
            else
            {
                _gpuBox.Items.AddRange(new object[]
                {
                    "auto — auto-detect (RTX CUDA / AMD Vulkan / CPU)",
                    "cuda — NVIDIA GeForce RTX (CUDA 12.4)",
                    "vulkan — AMD Radeon / Intel Arc (Vulkan)",
                    "cpu — CPU only"
                });
            }
            _gpuBox.SelectedIndex = prevIdx >= 0 && prevIdx < 4 ? prevIdx : 0;
        }

        private string SelectedBackend()
        {
            switch (_gpuBox.SelectedIndex)
            {
                case 1: return "cuda";
                case 2: return "vulkan";
                case 3: return "cpu";
                default: return "auto";
            }
        }

        private void StartInstall()
        {
            if (_installing) return;
            string rawDir = (_dirBox.Text ?? "").Trim();
            if (string.IsNullOrEmpty(rawDir))
            {
                MessageBox.Show(this, Tr("dir"), Tr("err_title"), MessageBoxButtons.OK, MessageBoxIcon.Error);
                return;
            }
            string installDir = Path.GetFullPath(Environment.ExpandEnvironmentVariables(rawDir));
            string backend = SelectedBackend();
            string lang = _lang;
            bool makeDesktop = _desktopCb.Checked;
            bool makeStart = _startMenuCb.Checked;
            bool launchAfter = _launchCb.Checked;

            _installing = true;
            _installBtn.Enabled = false;
            _installBtn.Text = Tr("installing");
            _browseBtn.Enabled = false;
            _profileDirBtn.Enabled = false;
            _closeBtn.Enabled = false;
            _langBox.Enabled = false;

            var thread = new Thread(() => RunInstallWorker(installDir, backend, lang, makeDesktop, makeStart, launchAfter))
            {
                IsBackground = true
            };
            thread.Start();
        }

        private void Ui(Action act)
        {
            if (!IsDisposed)
                BeginInvoke(act);
        }

        private void RunInstallWorker(string installDir, string backend, string lang, bool makeDesktop, bool makeStart, bool launchAfter)
        {
            try
            {
                Directory.CreateDirectory(installDir);
                Assembly asm = Assembly.GetExecutingAssembly();
                using (Stream res = asm.GetManifestResourceStream("installer_payload.zip"))
                {
                    if (res == null)
                        throw new InvalidOperationException("Embedded installer_payload.zip was not found.");

                    using (var zf = new ZipArchive(res, ZipArchiveMode.Read))
                    {
                        int total = Math.Max(zf.Entries.Count, 1);
                        int count = 0;
                        string fullRoot = Path.GetFullPath(installDir).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
                        foreach (ZipArchiveEntry entry in zf.Entries)
                        {
                            count++;
                            if (string.IsNullOrEmpty(entry.Name))
                                continue;
                            string rel = entry.FullName.Replace('/', Path.DirectorySeparatorChar);
                            string target = Path.GetFullPath(Path.Combine(installDir, rel));
                            if (!target.StartsWith(fullRoot, StringComparison.OrdinalIgnoreCase))
                                throw new InvalidOperationException("Unsafe archive entry: " + entry.FullName);

                            string parent = Path.GetDirectoryName(target);
                            if (!string.IsNullOrEmpty(parent))
                                Directory.CreateDirectory(parent);
                            entry.ExtractToFile(target, true);

                            if (count == total || count % 15 == 0)
                            {
                                int pct = Math.Min(1000, (int)((count * 1000L) / total));
                                string msg = lang == "ru"
                                    ? string.Format("Распаковка файлов ({0}/{1})...", count, total)
                                    : string.Format("Extracting files ({0}/{1})...", count, total);
                                Ui(() =>
                                {
                                    _progress.Value = pct;
                                    _statusLbl.Text = msg;
                                });
                            }
                        }
                    }
                }

                Ui(() => _statusLbl.Text = Tr("cfg"));
                WriteConfig(Path.Combine(installDir, "config.json"), lang, backend);

                Ui(() => _statusLbl.Text = Tr("links"));
                string exePath = Path.Combine(installDir, ExeName);
                var links = new List<string>();
                if (makeDesktop)
                {
                    string lnk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), AppName + ".lnk");
                    CreateShortcut(exePath, lnk, installDir);
                    links.Add(lnk);
                }
                if (makeStart)
                {
                    string lnk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), AppName + ".lnk");
                    CreateShortcut(exePath, lnk, installDir);
                    links.Add(lnk);
                }
                WriteUninstaller(installDir, exePath, links);

                Ui(() =>
                {
                    _installing = false;
                    _progress.Value = 1000;
                    _statusLbl.Text = Tr("done");
                    _closeBtn.Enabled = true;
                    if (launchAfter && File.Exists(exePath))
                    {
                        Process.Start(new ProcessStartInfo
                        {
                            FileName = exePath,
                            WorkingDirectory = installDir,
                            UseShellExecute = true
                        });
                        Close();
                        return;
                    }
                    MessageBox.Show(this, Tr("done") + "\n" + installDir, AppName, MessageBoxButtons.OK, MessageBoxIcon.Information);
                    _installBtn.Enabled = true;
                    _installBtn.Text = Tr("install");
                    _browseBtn.Enabled = true;
                    _profileDirBtn.Enabled = true;
                    _langBox.Enabled = true;
                });
            }
            catch (Exception ex)
            {
                string detail = ex is UnauthorizedAccessException ? (ex.Message + Tr("err_access_hint")) : ex.Message;
                Ui(() =>
                {
                    _installing = false;
                    _installBtn.Enabled = true;
                    _installBtn.Text = Tr("install");
                    _browseBtn.Enabled = true;
                    _profileDirBtn.Enabled = true;
                    _closeBtn.Enabled = true;
                    _langBox.Enabled = true;
                    MessageBox.Show(this, detail, Tr("err_title"), MessageBoxButtons.OK, MessageBoxIcon.Error);
                });
            }
        }

        private static void WriteConfig(string cfgPath, string lang, string backend)
        {
            string json =
                "{\n" +
                "  \"ui_language\": \"" + EscapeJson(lang) + "\",\n" +
                "  \"gpu_backend\": \"" + EscapeJson(backend) + "\",\n" +
                "  \"stop_engines_on_studio_close\": false,\n" +
                "  \"minimize_to_tray\": true,\n" +
                "  \"ports\": {\n" +
                "    \"koboldcpp\": 5001,\n" +
                "    \"llama_server\": 5002,\n" +
                "    \"comfyui\": 8188,\n" +
                "    \"fastapi\": 8000\n" +
                "  },\n" +
                "  \"paths\": {\n" +
                "    \"koboldcpp_exe\": \"\",\n" +
                "    \"llama_exe\": \"\",\n" +
                "    \"comfyui_path\": \"\",\n" +
                "    \"rp_model\": \"\",\n" +
                "    \"boorunl_model\": \"\"\n" +
                "  }\n" +
                "}\n";
            File.WriteAllText(cfgPath, json, Encoding.UTF8);
        }

        private static string EscapeJson(string s)
        {
            return (s ?? "").Replace("\\", "\\\\").Replace("\"", "\\\"");
        }

        private static void CreateShortcut(string targetPath, string shortcutPath, string workDir)
        {
            try
            {
                string dir = Path.GetDirectoryName(shortcutPath);
                if (!string.IsNullOrEmpty(dir))
                    Directory.CreateDirectory(dir);
                Type shellType = Type.GetTypeFromProgID("WScript.Shell");
                if (shellType == null) return;
                dynamic shell = Activator.CreateInstance(shellType);
                dynamic shortcut = shell.CreateShortcut(shortcutPath);
                shortcut.TargetPath = targetPath;
                shortcut.WorkingDirectory = workDir;
                shortcut.IconLocation = targetPath + ",0";
                shortcut.Save();
                Marshal.FinalReleaseComObject(shortcut);
                Marshal.FinalReleaseComObject(shell);
            }
            catch
            {
                // Non-fatal if shortcut creation fails
            }
        }

        private static void WriteUninstaller(string installDir, string exePath, List<string> links)
        {
            var sb = new StringBuilder();
            sb.AppendLine("$ErrorActionPreference = 'SilentlyContinue'");
            foreach (string link in links)
                sb.AppendLine("Remove-Item -LiteralPath '" + link.Replace("'", "''") + "' -Force");
            sb.AppendLine("Remove-Item -Path 'HKCU:\\" + RegKey + "' -Force");
            sb.AppendLine("Start-Sleep -Milliseconds 300");
            sb.AppendLine("Remove-Item -LiteralPath '" + installDir.Replace("'", "''") + "' -Recurse -Force");

            string uninstallScript = Path.Combine(installDir, "uninstall.ps1");
            File.WriteAllText(uninstallScript, sb.ToString(), Encoding.UTF8);

            try
            {
                using (RegistryKey key = Registry.CurrentUser.CreateSubKey(RegKey))
                {
                    if (key != null)
                    {
                        key.SetValue("DisplayName", AppName);
                        key.SetValue("DisplayVersion", AppVersion);
                        key.SetValue("InstallLocation", installDir);
                        key.SetValue("DisplayIcon", exePath + ",0");
                        key.SetValue("UninstallString", "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"" + uninstallScript + "\"");
                        key.SetValue("NoModify", 1, RegistryValueKind.DWord);
                        key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                    }
                }
            }
            catch
            {
                // Ignore registry restrictions
            }
        }
    }
}
