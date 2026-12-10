# First start: puts a private copy of Python in runtime\python, installs the tested packages,
# adds a desktop shortcut. Called by run.bat; nothing is installed system-wide.
param([switch]$NoShortcut)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Root = Split-Path -Parent $PSScriptRoot
$Rt = Join-Path $Root 'runtime'
$Py = Join-Path $Rt 'python'
$Tmp = Join-Path $Rt 'download'

$PyUrl = 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip'
$PySha = '4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3'
$PipUrl = 'https://files.pythonhosted.org/packages/81/58/267b69da183283de67d6f1567dca30b7725f556a5a96451a096e426097e4/pip-26.3.1-py3-none-any.whl'
$PipSha = '5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb'

function Get-Checked($Url, $Out, $Sha) {
    Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $Out
    $h = (Get-FileHash $Out -Algorithm SHA256).Hash.ToLower()
    if ($h -ne $Sha) { Remove-Item $Out -Force; throw "Checksum mismatch for $Url" }
}

try {
    Write-Host ''
    Write-Host '  Qwen4-35B-A3B Desktop UI: first start' -ForegroundColor Cyan
    Write-Host '  This takes a minute or two and happens only once.'
    Write-Host ''
    New-Item -ItemType Directory -Force $Tmp | Out-Null

    if (-not (Test-Path (Join-Path $Py 'python.exe'))) {
        Write-Host '  [1/3] Downloading Python 3.12 (11 MB)...'
        $zip = Join-Path $Tmp 'python.zip'
        Get-Checked $PyUrl $zip $PySha
        Expand-Archive -Path $zip -DestinationPath $Py -Force
    } else { Write-Host '  [1/3] Python is already here.' }
    # Let this Python load installed packages and the app's own modules (..\.. is the app folder).
    Set-Content -Path (Join-Path $Py 'python312._pth') -Encoding Ascii -Value "python312.zip`r`n.`r`nLib\site-packages`r`n..\..`r`nimport site"

    $pyExe = Join-Path $Py 'python.exe'
    if (-not (Test-Path (Join-Path $Py 'Lib\site-packages\pip'))) {
        Write-Host '  [2/3] Installing pip...'
        $whl = Join-Path $Tmp 'pip.zip'  # a wheel is a zip file; unpacking it into site-packages installs pip
        Get-Checked $PipUrl $whl $PipSha
        Expand-Archive -Path $whl -DestinationPath (Join-Path $Py 'Lib\site-packages') -Force
        & $pyExe -m pip --version | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'pip could not be installed.' }
    } else { Write-Host '  [2/3] pip is already here.' }

    Write-Host '  [3/3] Installing the app''s packages...'
    & $pyExe -m pip install --no-warn-script-location --disable-pip-version-check -q -r (Join-Path $PSScriptRoot 'requirements-lock.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Some packages could not be installed. Check your internet connection and run run.bat again.' }

    if (-not $NoShortcut) {
        $lnkPath = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Your Local AI.lnk'
        $ws = New-Object -ComObject WScript.Shell
        $lnk = $ws.CreateShortcut($lnkPath)
        $lnk.TargetPath = Join-Path $Py 'pythonw.exe'
        $lnk.Arguments = '"' + (Join-Path $Root 'app.py') + '"'
        $lnk.WorkingDirectory = $Root
        $lnk.IconLocation = Join-Path $Root 'assets\qwen4-35b-a3b-desktop-ui.ico'
        $lnk.Save()
        Write-Host '  Added "Your Local AI" to your desktop.'
    }
    Remove-Item $Tmp -Recurse -Force -ErrorAction SilentlyContinue
    Set-Content -Path (Join-Path $Rt 'ready') -Value 'ok'
    Write-Host '  Done. Opening the app...' -ForegroundColor Green
    exit 0
} catch {
    Write-Host ''
    Write-Host ('  Setup failed: ' + $_.Exception.Message) -ForegroundColor Red
    Write-Host '  Fix the problem above and double-click run.bat again; it continues where it stopped.'
    exit 1
}
