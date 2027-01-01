# Start Aperture Terminal on Windows. Called by start.bat. A missing Python is fetched from its official source into the
# .tools folder, checked against a fixed fingerprint.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Set-Location (Split-Path $PSScriptRoot)
$check = 'import sys, sysconfig, venv, ensurepip; sys.exit(not ((3, 11) <= sys.version_info[:2] <= (3, 13) and sysconfig.get_platform() == ''win-amd64''))'

function Test-Python($exe, $pre) {
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { return $false }
    $ErrorActionPreference = 'Continue'  # the Microsoft Store placeholder writes an error instead of running
    try { & $exe @pre -c $check 2>&1 | Out-Null; return $LASTEXITCODE -eq 0 } catch { return $false }
}
if ($env:APERTURE_PRIVATE_TOOLS -ne '1') {
    foreach ($c in @(@('py', '-3.13'), @('py', '-3.12'), @('py', '-3.11'), @('python'))) {
        $pre = @($c | Select-Object -Skip 1)
        if (Test-Python $c[0] $pre) { & $c[0] @pre start.py @args; exit $LASTEXITCODE }
    }
}
$version = '0.11.32'
$sum = 'acfde570451cfdb8689fa159a138ee805ba4e241c466432750302c86254b0984'
$tools = Join-Path (Get-Location) '.tools'
$folder = Join-Path $tools "uv-$version"
$uv = Join-Path $folder 'uv.exe'
if (-not (Test-Path $uv)) {
    Write-Host 'No suitable Python found. Fetching a private copy into .tools (about 60 MB, once).'
    New-Item -ItemType Directory -Force $tools | Out-Null
    $file = Join-Path $tools 'uv.zip'
    [Net.ServicePointManager]::SecurityProtocol = 'Tls12'
    Invoke-WebRequest -UseBasicParsing "https://github.com/astral-sh/uv/releases/download/$version/uv-x86_64-pc-windows-msvc.zip" -OutFile $file
    if ((Get-FileHash $file -Algorithm SHA256).Hash -ne $sum) {
        Remove-Item $file
        Write-Host 'The download does not match its fingerprint, so it was deleted. Try again later.'
        exit 1
    }
    $part = Join-Path $tools 'uv.part'
    foreach ($old in @($part, $folder)) { if (Test-Path $old) { Remove-Item $old -Recurse -Force } }
    Expand-Archive $file $part
    Rename-Item $part $folder  # only once complete, so an interrupted start can simply be repeated
    Remove-Item $file
}
$env:UV_PYTHON_INSTALL_DIR = Join-Path $tools 'python'
$env:UV_CACHE_DIR = Join-Path $tools 'cache'
$env:UV_PYTHON_INSTALL_BIN = '0'
$env:UV_PYTHON_INSTALL_REGISTRY = '0'
$env:UV_NO_CONFIG = '1'
& $uv run --no-project --managed-python --python 3.13 start.py @args
exit $LASTEXITCODE
