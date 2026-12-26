# Owner PC only. The caller supplies a trusted, already assembled private bundle.
# Run from this checkout, never from a downloaded executable or from CI.
param(
    [Parameter(Mandatory=$true)][string]$Bundle,
    [string]$DesktopDirectory = '',
    [string]$PreviousTarget = '',
    [string]$Python = 'python'
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Set-MediaToolkitShortcut([string]$Exe, [string]$Desktop, [string]$Previous) {
    $folder = [IO.Path]::GetDirectoryName($Exe)
    $link = Join-Path $Desktop 'MediaToolkit.lnk'
    $marker = 'MediaToolkit - pachet local verificat'
    $id = [Guid]::NewGuid().ToString('N')
    $stage = Join-Path $Desktop "MediaToolkit.$id.lnk"
    $backup = Join-Path $Desktop "MediaToolkit.$id.previous.lnk"
    $shell = New-Object -ComObject WScript.Shell
    $oldHash = $null
    if (Test-Path -LiteralPath $link) {
        $item = Get-Item -LiteralPath $link -Force
        if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'Refusing to replace a redirected shortcut or directory.'
        }
        $oldHash = (Get-FileHash -LiteralPath $link).Hash
        $old = $shell.CreateShortcut($link)
        $managed = $old.Description -ceq $marker
        $expected = $Previous -and $old.TargetPath -eq $Previous
        if (($old.Arguments -ne '') -or ([IO.Path]::GetFileName($old.TargetPath) -ne 'MediaToolkit.exe') -or
            (!$managed -and !$expected)) {
            throw 'Existing MediaToolkit.lnk is not managed or points elsewhere. Left unchanged.'
        }
    }
    function Assert-MediaToolkitShortcut([string]$Path) {
        $read = $shell.CreateShortcut($Path)
        if ($read.TargetPath -ne $Exe -or $read.WorkingDirectory -ne $folder -or
            $read.Arguments -ne '' -or $read.Description -cne $marker) {
            throw 'Shortcut read-back failed.'
        }
    }
    try {
        $new = $shell.CreateShortcut($stage)
        $new.TargetPath = $Exe
        $new.WorkingDirectory = $folder
        $new.IconLocation = "$Exe,0"
        $new.Description = $marker
        $new.Save()
        Assert-MediaToolkitShortcut $stage
        if ($oldHash) {
            if ((Get-FileHash -LiteralPath $link).Hash -ne $oldHash) { throw 'Existing shortcut changed.' }
            [IO.File]::Replace($stage, $link, $backup)
            try {
                if ((Get-FileHash -LiteralPath $backup).Hash -ne $oldHash) { throw 'Shortcut changed during update.' }
                Assert-MediaToolkitShortcut $link
            } catch {
                [IO.File]::Replace($backup, $link, $stage)
                throw
            }
            Remove-Item -LiteralPath $backup
        } else {
            [IO.File]::Move($stage, $link)
            Assert-MediaToolkitShortcut $link
        }
        Write-Host "Verified shortcut $link -> $Exe"
    } finally {
        if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage }
    }
}

if ($env:OS -ne 'Windows_NT' -or $env:CI) { throw 'Private Windows desktop required.' }
if (!$DesktopDirectory) { $DesktopDirectory = [Environment]::GetFolderPath('DesktopDirectory') }
$desktop = Get-Item -LiteralPath $DesktopDirectory -Force
if (!$desktop.PSIsContainer -or ($desktop.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
    throw 'Choose the real desktop folder.'
}
$package = (Resolve-Path -LiteralPath $Bundle).ProviderPath
$exe = Join-Path $package 'MediaToolkit.exe'
Push-Location -LiteralPath (Join-Path $PSScriptRoot '..')
try {
    # Validate from source before running the EXE, and rerun checks from this exact path.
    # An unsigned manifest checks integrity only. No user media are supplied to the smoke tests.
    $validate = @'
import ctypes as c
import json, os, subprocess, sys, tempfile, time
from pathlib import Path
from media_toolkit.package_verify import verify_package

root = Path(sys.argv[1])
exe = root / 'MediaToolkit.exe'
env = dict(os.environ, PATH=os.path.join(os.environ['SystemRoot'], 'System32'))
count = verify_package(root, strict=True)
print('Verified files:', count, flush=True)
for tool in ('ffmpeg.exe', 'ffprobe.exe', 'ffplay.exe', 'MediaThumbnail.dll', 'untrunc.exe'):
    if not (root / 'tools' / tool).is_file():
        raise ValueError('Missing private runtime component: ' + tool)

with tempfile.TemporaryDirectory(prefix='mt-release-') as tmp:
    for mode in ('doctor', 'acceptance'):
        report = Path(tmp) / (mode + '.json')
        subprocess.run([exe, '--' + mode, report, 'Economic'], cwd=root, env=env,
                       timeout=600, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        data = json.loads(report.read_text('utf-8-sig'))
        if data['ready'] is not True:
            raise ValueError('Failed ' + mode)
        if mode == 'doctor':
            if (data['system']['frozen'] is not True or data['smoke']['status'] != 'pass'
                    or data['scalar_smoke']['status'] != 'pass'):
                raise ValueError('Frozen diagnostic failed')
            for name in ('ffmpeg', 'ffprobe', 'ffplay'):
                if Path(data['tools'][name]['path']) != root / 'tools' / (name + '.exe'):
                    raise ValueError('External runtime detected: ' + name)
        else:
            checks = data['checks']
            if data['frozen'] is not True or len(checks) != 11:
                raise ValueError('Incomplete frozen acceptance')
            for row in checks:
                if row['status'] != 'pass':
                    if row['name'] != 'Thumbnail Fixer' or row['status'] != 'manual':
                        raise ValueError('Failed ' + row['name'])
                    print('Thumbnail Fixer requires manual verification')
        print('PASS', mode, flush=True)

# Only close a window belonging to the copy just launched.
user = c.windll.user32
windows = []
@c.WINFUNCTYPE(c.c_int, c.c_void_p, c.c_void_p)
def inspect(hwnd, _):
    pid = c.c_uint()
    user.GetWindowThreadProcessId(c.c_void_p(hwnd), c.byref(pid))
    if pid.value == process.pid:
        title = c.create_unicode_buffer(256)
        user.GetWindowTextW(c.c_void_p(hwnd), title, len(title))
        if title.value == 'Media Toolkit':
            windows.append(hwnd)
    return True

startup = subprocess.STARTUPINFO()
startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
startup.wShowWindow = subprocess.SW_HIDE
process = subprocess.Popen([exe], cwd=root, env=env, startupinfo=startup)
try:
    deadline = time.monotonic() + 45
    while not windows and process.poll() is None and time.monotonic() < deadline:
        user.EnumWindows(inspect, 0)
        time.sleep(.15)
    if not windows or process.poll() is not None:
        raise ValueError('No Media Toolkit main window')
    user.PostMessageW(c.c_void_p(windows[0]), 0x0010, 0, 0)
    if process.wait(timeout=30) != 0:
        raise ValueError('Failed to close GUI')
finally:
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=10)
print('PASS GUI')
verify_package(root, strict=True)
'@
    $validate | & $Python -E - $package
    if ($LASTEXITCODE -ne 0) { throw 'Private bundle validation failed. Shortcut unchanged.' }
    Set-MediaToolkitShortcut $exe $desktop.FullName $PreviousTarget
} finally {
    Pop-Location
}
