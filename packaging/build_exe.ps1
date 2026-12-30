# Nuitka 构建 RPA执行器（standalone，免管理员，随包 WebView2 Fixed Version）
# 用法：pwsh -File packaging\build_exe.ps1 [-SkipWeb] [-SkipNuitka]
param(
    [switch]$SkipWeb,
    [switch]$SkipNuitka,
    [string]$OutputDir = "D:\Projects\rpa-executor\packaging\output"
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$VenvPy = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPy)) { throw "未找到执行器 venv：$VenvPy" }
$webviewDir = (& $VenvPy -c "import webview, os; print(os.path.dirname(webview.__file__))").Trim()
if (-not (Test-Path (Join-Path $webviewDir "lib"))) { throw "未定位到 pywebview 包目录：$webviewDir" }

# 1) 前端构建（除非 -SkipWeb）
if (-not $SkipWeb) {
    Write-Host "[1/5] 构建前端 web ..."
    Push-Location (Join-Path $Root "web")
    try {
        npm run build
        if ($LASTEXITCODE -ne 0) { throw "npm run build 失败" }
    } finally { Pop-Location }
    $webSrc = Join-Path $Root "web\dist"
    $webDst = Join-Path $Root "src\rpa_executor\resources\web"
    if (Test-Path $webDst) { Remove-Item $webDst -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $webDst | Out-Null
    Copy-Item (Join-Path $webSrc "*") $webDst -Recurse -Force
}
if (-not (Test-Path (Join-Path $Root "src\rpa_executor\resources\web\index.html")) -or
    -not (Test-Path (Join-Path $Root "src\rpa_executor\resources\web\activation.html"))) {
    throw "缺少前端构建产物 src\rpa_executor\resources\web\index.html 或 activation.html"
}

# 2) 依赖文件预检
$webviewLib = Join-Path $webviewDir "lib"
$webviewJs = Join-Path $webviewDir "js"
$ffmpeg = Join-Path $Root "packaging\tools\ffmpeg.exe"
$icon = Join-Path $Root "packaging\app.ico"
foreach ($p in @($webviewLib, $webviewJs, $ffmpeg, $icon)) {
    if (-not (Test-Path $p)) { throw "打包依赖缺失：$p" }
}

# 3) Nuitka 构建（除非 -SkipNuitka）
$nuitkaOut = Join-Path $OutputDir "nuitka"
$distDir = Join-Path $nuitkaOut "entry.dist"
if (-not $SkipNuitka) {
    Write-Host "[2/5] Nuitka standalone 构建（首次约数分钟）..."
    $env:NUITKA_CACHE_DIR = Join-Path $Root "packaging\.nuitka-cache"
    if (Test-Path $nuitkaOut) { Remove-Item $nuitkaOut -Recurse -Force }
    $common = @(
        "-m", "nuitka",
        "--standalone",
        "--assume-yes-for-downloads",
        "--windows-console-mode=disable",
        "--output-dir=$nuitkaOut",
        "--output-filename=RPA执行器.exe",
        "--product-name=RPA执行器",
        "--file-description=RPA执行器",
        "--company-name=RPA执行器",
        "--copyright=RPA执行器",
        "--file-version=1.0.0.0",
        "--product-version=1.0.0.0",
        "--windows-icon-from-ico=$icon",
        "--include-package=rpa_executor",
        "--include-data-dir=$(Join-Path $Root 'src\rpa_executor\resources')=resources",
        "--nofollow-import-to=pytest",
        "--nofollow-import-to=tkinter",
        "--nofollow-import-to=unittest",
        "$Root\packaging\entry.py"
    )
    & $VenvPy @common
    if ($LASTEXITCODE -ne 0) { throw "Nuitka 构建失败（exit=$LASTEXITCODE）" }
}
if (-not (Test-Path $distDir)) { throw "未找到 Nuitka 输出目录：$distDir" }

# 4) 组装 output\app
Write-Host "[3/5] 组装 output\app ..."
$appDir = Join-Path $OutputDir "app"
if (Test-Path $appDir) { Remove-Item $appDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $appDir | Out-Null
Copy-Item (Join-Path $distDir "*") $appDir -Recurse -Force

# WebView2 Fixed Version 运行时
$wvSrc = Join-Path $Root "packaging\runtime\webview2_extract\Microsoft.WebView2.FixedVersionRuntime.159.0.4402.78.x64"
if (-not (Test-Path (Join-Path $wvSrc "msedgewebview2.exe"))) { throw "WebView2 运行时目录缺失：$wvSrc" }
$wvDst = Join-Path $appDir "runtime\WebView2"
New-Item -ItemType Directory -Force -Path $wvDst | Out-Null
Write-Host "[4/5] 复制 WebView2 Fixed Version 运行时（约 939MB）..."
Copy-Item (Join-Path $wvSrc "*") $wvDst -Recurse -Force

# ffmpeg
$toolsDst = Join-Path $appDir "tools"
New-Item -ItemType Directory -Force -Path $toolsDst | Out-Null
Copy-Item $ffmpeg (Join-Path $toolsDst "ffmpeg.exe") -Force

# 校验关键文件
$required = @(
    (Join-Path $appDir "RPA执行器.exe"),
    (Join-Path $appDir "resources\web\index.html"),
    (Join-Path $appDir "resources\web\activation.html"),
    (Join-Path $appDir "resources\public_key.b64"),
    (Join-Path $appDir "webview\lib"),
    (Join-Path $appDir "webview\js"),
    (Join-Path $appDir "runtime\WebView2\msedgewebview2.exe"),
    (Join-Path $appDir "tools\ffmpeg.exe")
)
foreach ($p in $required) {
    if (-not (Test-Path $p)) { throw "组装结果缺少：$p" }
}
$size = (Get-ChildItem $appDir -Recurse -File | Measure-Object Length -Sum).Sum
Write-Host ("[5/5] 完成：{0}（{1:N1} MB）" -f $appDir, ($size / 1MB))