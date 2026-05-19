# setup_desktop_shortcuts.ps1
# 在桌面建立三套 GUI 的 Windows 捷徑（.lnk）
# 執行：.\setup_desktop_shortcuts.ps1

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Desktop     = [Environment]::GetFolderPath("Desktop")
$WshShell    = New-Object -ComObject WScript.Shell

$apps = @(
    @{
        Name    = "ExamParser - Importer"
        Bat     = "$ProjectRoot\launch_importer.bat"
        Icon    = "$ProjectRoot\assets\icons\importer.ico"
        Desc    = "ExamParser 入庫：PDF OCR + 題庫入庫"
    },
    @{
        Name    = "ExamParser - Review"
        Bat     = "$ProjectRoot\launch_review.bat"
        Icon    = "$ProjectRoot\assets\icons\review.ico"
        Desc    = "ExamParser 審核：人工審閱與校正"
    },
    @{
        Name    = "ExamParser - Exporter"
        Bat     = "$ProjectRoot\launch_exporter.bat"
        Icon    = "$ProjectRoot\assets\icons\exporter.ico"
        Desc    = "ExamParser 出庫：篩選題目並匯出 Word"
    },
    @{
        Name    = "ExamParser - Manager"
        Bat     = "$ProjectRoot\launch_manager.bat"
        Icon    = "$ProjectRoot\assets\icons\manager.ico"
        Desc    = "ExamParser 管理：資料庫批次管理與群組分類"
    }
)

foreach ($app in $apps) {
    $lnkPath  = Join-Path $Desktop "$($app.Name).lnk"
    $shortcut = $WshShell.CreateShortcut($lnkPath)

    $shortcut.TargetPath       = $app.Bat
    $shortcut.WorkingDirectory = $ProjectRoot
    $shortcut.Description      = $app.Desc
    $shortcut.WindowStyle      = 7   # 7 = minimized（不顯示 cmd 視窗閃爍）

    if (Test-Path $app.Icon) {
        $shortcut.IconLocation = "$($app.Icon),0"
    }

    $shortcut.Save()
    Write-Host "  OK  $($app.Name).lnk -> $lnkPath"
}

Write-Host ""
Write-Host "Done. $($apps.Count) shortcuts created on Desktop."
