using System;
using System.IO;
using System.Drawing;
using System.Windows.Forms;

internal static class Chooser
{
    internal static string Pick(IWin32Window owner, string kind, string current)
    {
        if (kind == "projects") {
            using (var picker = new FolderBrowserDialog()) {
                picker.Description = "请选择专业版中已设定的全离线默认工程目录，勿选择具体的工程子目录。";
                picker.ShowNewFolderButton = false;
                if (Directory.Exists(current)) picker.SelectedPath = current;
                return picker.ShowDialog(owner) == DialogResult.OK ? picker.SelectedPath : null;
            }
        }
        bool exe = kind == "eda";
        using (var picker = new OpenFileDialog()) {
            picker.Title = exe ? "选择官方专业版 lceda-pro.exe" :
                kind == "candidate" ? "选择改后版本，须为已关闭的独立工程副本" : "选择独立、已关闭的工程副本";
            picker.Filter = exe ? "专业版程序|lceda-pro.exe" : "专业版目录工程|*.eprj3";
            picker.CheckFileExists = true;
            picker.RestoreDirectory = true;
            if (File.Exists(current)) picker.InitialDirectory = Path.GetDirectoryName(current);
            return picker.ShowDialog(owner) == DialogResult.OK ? picker.FileName : null;
        }
    }

    // 密钥只在本机原生对话框输入一次，不交给网页，也不使用浏览器密码保存功能。
    internal static string AskKey(Form owner, string model)
    {
        using (var dialog = new Form()) {
            dialog.Text = "授权本次模型调用";
            dialog.Font = owner.Font;
            dialog.FormBorderStyle = FormBorderStyle.FixedDialog;
            dialog.StartPosition = FormStartPosition.CenterParent;
            dialog.MinimizeBox = dialog.MaximizeBox = false;
            dialog.AutoScaleDimensions = new SizeF(96F, 96F);
            dialog.AutoScaleMode = AutoScaleMode.Dpi;
            dialog.ClientSize = new Size(490, 212);
            var notice = new Label { Left=22, Top=19, Width=450, Height=91,
                Text=model + "\n只发送所示公开题，可能产生 API 费用。不发送个人工程。\n请输入本次 API 密钥，关闭后不保存。" };
            var key = new TextBox { Left=22, Top=108, Width=443, MaxLength=512, UseSystemPasswordChar=true };
            var yes = new Button { Left=332, Top=157, Width=133, Height=34, Text="同意并调用", DialogResult=DialogResult.OK };
            var no = new Button { Left=233, Top=157, Width=90, Height=34, Text="取消", DialogResult=DialogResult.Cancel };
            dialog.Controls.AddRange(new Control[] { notice, key, yes, no });
            dialog.CancelButton = no;
            dialog.AcceptButton = yes;
            string answer = dialog.ShowDialog(owner) == DialogResult.OK ? key.Text : null;
            key.Clear();
            return answer;
        }
    }
}
