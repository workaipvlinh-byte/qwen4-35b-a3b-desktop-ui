# First start: puts a private copy of Python in runtime\python, installs the tested packages,
# adds a desktop shortcut. Called by run.bat; nothing is installed system-wide.
param([switch]$NoShortcut, [switch]$TestWebView2Download)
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

# Microsoft Edge WebView2 shows the app's window. Windows 11 has it; some Windows 10 PCs don't.
$Wv2Id = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
$Wv2Url = 'https://go.microsoft.com/fwlink/p/?LinkId=2124703'   # Microsoft's Evergreen bootstrapper

function Test-WebView2 {
    foreach ($k in @("HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\$Wv2Id",
                     "HKLM:\SOFTWARE\Microsoft\EdgeUpdate\Clients\$Wv2Id",
                     "HKCU:\Software\Microsoft\EdgeUpdate\Clients\$Wv2Id")) {
        $v = (Get-ItemProperty -Path $k -ErrorAction SilentlyContinue).pv
        if ($v -and $v -ne '0.0.0.0') { return $true }
    }
    return $false
}

# Microsoft root CAs that sign its installers (thumbprints). The WebView2 setup chained to 2011 on 2026-12-10.
$MsRoots = @(
    '8F43288AD272F3103B6FB1428485EA3014C0BCFE',  # Microsoft Root Certificate Authority 2011
    '3B1EFD3A66EA28B16697394703A72CA340A05BD5'   # Microsoft Root Certificate Authority 2010
)

function Assert-MicrosoftSigned($Path) {
    # The download link always serves the newest installer, so a fixed hash can't be used. Instead require:
    # a valid signature, signer CN and O exactly "Microsoft Corporation", and a chain ending at a Microsoft root.
    $sig = Get-AuthenticodeSignature $Path
    $c = $sig.SignerCertificate
    $ok = $sig.Status -eq 'Valid' -and $c -ne $null
    if ($ok) {
        $cn = $c.GetNameInfo([System.Security.Cryptography.X509Certificates.X509NameType]::SimpleName, $false)
        $o = @(($c.SubjectName.Format($true) -split "`r?`n") | Where-Object { $_ -ceq 'O=Microsoft Corporation' })
        $chain = New-Object System.Security.Cryptography.X509Certificates.X509Chain
        $built = $chain.Build($c)
        $root = if ($chain.ChainElements.Count) { $chain.ChainElements[$chain.ChainElements.Count - 1].Certificate.Thumbprint } else { '' }
        $ok = $built -and $cn -ceq 'Microsoft Corporation' -and $o.Count -eq 1 -and ($MsRoots -contains $root)
    }
    if (-not $ok) {
        Remove-Item $Path -Force -ErrorAction SilentlyContinue
        throw 'The WebView2 installer is not signed by Microsoft. Stopped for safety.'
    }
}

function Get-WebView2Setup($Out) {
    Invoke-WebRequest -UseBasicParsing -Uri $Wv2Url -OutFile $Out
    Assert-MicrosoftSigned $Out
}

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

    if ($TestWebView2Download) {
        Get-WebView2Setup (Join-Path $Tmp 'MicrosoftEdgeWebview2Setup.exe')
        Write-Host '  WebView2 installer downloaded and signed by Microsoft.'
        exit 0
    }

    if (Test-WebView2) {
        Write-Host '  [1/4] Microsoft WebView2 is already installed.'
    } else {
        Write-Host '  [1/4] Installing Microsoft WebView2 (it shows the app window)...'
        $wv2 = Join-Path $Tmp 'MicrosoftEdgeWebview2Setup.exe'
        Get-WebView2Setup $wv2
        Assert-MicrosoftSigned $wv2  # check again right before running it
        Start-Process -FilePath $wv2 -ArgumentList '/silent', '/install' -Wait
        if (-not (Test-WebView2)) {
            throw 'WebView2 could not be installed. Install it from https://developer.microsoft.com/microsoft-edge/webview2/ and run run.bat again.'
        }
    }

    if (-not (Test-Path (Join-Path $Py 'python.exe'))) {
        Write-Host '  [2/4] Downloading Python 3.12 (11 MB)...'
        $zip = Join-Path $Tmp 'python.zip'
        Get-Checked $PyUrl $zip $PySha
        Expand-Archive -Path $zip -DestinationPath $Py -Force
    } else { Write-Host '  [2/4] Python is already here.' }
    # Let this Python load installed packages and the app's own modules (..\.. is the app folder).
    Set-Content -Path (Join-Path $Py 'python312._pth') -Encoding Ascii -Value "python312.zip`r`n.`r`nLib\site-packages`r`n..\..`r`nimport site"

    $pyExe = Join-Path $Py 'python.exe'
    if (-not (Test-Path (Join-Path $Py 'Lib\site-packages\pip'))) {
        Write-Host '  [3/4] Installing pip...'
        $whl = Join-Path $Tmp 'pip.zip'  # a wheel is a zip file; unpacking it into site-packages installs pip
        Get-Checked $PipUrl $whl $PipSha
        Expand-Archive -Path $whl -DestinationPath (Join-Path $Py 'Lib\site-packages') -Force
        & $pyExe -m pip --version | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'pip could not be installed.' }
    } else { Write-Host '  [3/4] pip is already here.' }

    Write-Host '  [4/4] Installing the app''s packages...'
    # proxy_tools ships only as source. The embeddable Python's fixed path (python312._pth) hides pip's isolated
    # build environment, so put setuptools in site-packages first and build without isolation.
    & $pyExe -m pip install --no-warn-script-location --disable-pip-version-check -q 'setuptools==84.2.1'
    if ($LASTEXITCODE -ne 0) { throw 'setuptools could not be installed. Check your internet connection and run run.bat again.' }
    & $pyExe -m pip install --no-warn-script-location --disable-pip-version-check -q --no-build-isolation -r (Join-Path $PSScriptRoot 'requirements-lock.txt')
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
