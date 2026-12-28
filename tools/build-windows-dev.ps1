# Development build. Optional local FFmpeg and hash-pinned Untrunc; no runtime download.
param(
    [string]$Python = "python",
    [switch]$SkipSourceTests,
    [string]$FFmpegBin = '',
    [string]$UntruncBin = '',
    [string]$UntruncSource = '',
    [string]$UntruncLicense = '',
    [switch]$NativeThumbnails,
    [string]$OwnerRelease = '',
    [string]$DesktopDirectory = '',
    [string]$PreviousTarget = ''
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'Build-ul trebuie rulat pe Windows.' }
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Push-Location $root
$savedPath = $env:PATH
try {
    # Resolve before the isolated runtime checks remove Python from PATH.
    $Python = (Get-Command $Python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
    $dist = Join-Path $root 'dist'
    if ($OwnerRelease) {
        if ($env:CI -or $SkipSourceTests -or !$UntruncBin) {
            throw 'Private promotion requires a local build with tests and pinned Untrunc.'
        }
        $NativeThumbnails = $true
        $dist = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OwnerRelease)
        if (Test-Path -LiteralPath $dist) { throw 'Choose a new private version directory.' }
    }
    if ($NativeThumbnails -and (!$FFmpegBin -or $env:VSCMD_ARG_TGT_ARCH -ne 'x64')) {
        throw 'Native thumbnails require -FFmpegBin and an x64 Visual Studio Native Tools prompt.'
    }
    & $Python -c "import sys; assert sys.version_info[:2] == (3,12), 'Python 3.12 required'"
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 indisponibil.' }
    $pyInstallerVersion = (& $Python -c "from importlib.metadata import version; print(version('pyinstaller'))").Trim()
    if ($LASTEXITCODE -ne 0 -or $pyInstallerVersion -ne '6.12.0') { throw 'PyInstaller 6.12.0 required.' }
    if (-not $SkipSourceTests) {
        & $Python -m unittest discover -s tests -v
        if ($LASTEXITCODE -ne 0) { throw 'Testele sursei au esuat.' }
    }
    & $Python -m compileall -q media_toolkit tests launch.py
    if ($LASTEXITCODE -ne 0) { throw 'Compilarea sursei a esuat.' }
    if ($OwnerRelease) { New-Item -ItemType Directory -Path $dist -ErrorAction Stop | Out-Null }
    & $Python -m PyInstaller --noconfirm --clean --windowed --onedir --distpath $dist --additional-hooks-dir tools/hooks --name MediaToolkit launch.py
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller a esuat.' }

    $bundle = (Resolve-Path -LiteralPath (Join-Path $dist 'MediaToolkit')).Path
    $exe = Join-Path $bundle 'MediaToolkit.exe'
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'EXE lipseste.' }
    Copy-Item -LiteralPath 'docs/WINDOWS_PORTABLE.md' -Destination (Join-Path $bundle 'README-WINDOWS.md')
    Copy-Item -LiteralPath 'tools/prepare-private.ps1' -Destination (Join-Path $bundle 'prepare-private.ps1')
    $pythonPrefix = (& $Python -c 'import sys; print(sys.prefix)').Trim()
    if ($LASTEXITCODE -ne 0) { throw 'Python prefix unavailable.' }
    $pyInstallerCopying = (& $Python -c "from importlib.metadata import distribution; d=distribution('pyinstaller'); print(next(str(d.locate_file(f)) for f in d.files or () if f.name.lower() == 'copying.txt'))").Trim()
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($pyInstallerCopying)) { throw 'PyInstaller COPYING.txt unavailable.' }
    $licenseFolder = Join-Path $bundle 'licenses'
    New-Item -ItemType Directory -Path $licenseFolder -Force | Out-Null
    $licenseNotices = @(
        [pscustomobject]@{ Source = (Join-Path $pythonPrefix 'LICENSE.txt'); Target = 'Python-LICENSE.txt' },
        [pscustomobject]@{ Source = (Join-Path $pythonPrefix 'tcl/tk8.6/license.terms'); Target = 'Tcl-Tk-LICENSE-TERMS.txt' },
        [pscustomobject]@{ Source = $pyInstallerCopying; Target = 'PyInstaller-COPYING.txt' }
    )
    foreach ($notice in $licenseNotices) {
        if (-not (Test-Path -LiteralPath $notice.Source -PathType Leaf)) {
            throw ('Required license notice missing: ' + $notice.Source)
        }
        $sourceItem = Get-Item -LiteralPath $notice.Source
        if ($sourceItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
            throw ('Redirected license notice refused: ' + $notice.Source)
        }
        $targetNotice = Join-Path $licenseFolder $notice.Target
        $sourceHash = (Get-FileHash -LiteralPath $notice.Source -Algorithm SHA256).Hash
        Copy-Item -LiteralPath $notice.Source -Destination $targetNotice
        if ((Get-FileHash -LiteralPath $targetNotice -Algorithm SHA256).Hash -ne $sourceHash) {
            throw ('License notice copy verification failed: ' + $notice.Target)
        }
    }
    $localTools = Join-Path $bundle 'tools'
    $bundled = -not [string]::IsNullOrWhiteSpace($FFmpegBin)
    $untruncBundled = -not [string]::IsNullOrWhiteSpace($UntruncBin)
    $untruncInputs = @($UntruncBin,$UntruncSource,$UntruncLicense)
    $specifiedUntruncInputs = @($untruncInputs | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
    if ($specifiedUntruncInputs.Count -notin @(0,3)) {
        throw 'Untrunc requires its verified runtime folder, source archive and COPYING notice.'
    }
    if ($bundled) {
        & $Python tools/stage_ffmpeg.py $FFmpegBin $localTools
        if ($LASTEXITCODE -ne 0) { throw 'Private runtime staging failed.' }
        foreach ($notice in @(@{ source = 'LICENSE'; target = 'FFmpeg-LICENSE.txt' },
                              @{ source = 'README.txt'; target = 'FFmpeg-BUILD-README.txt' })) {
            $sourceNotice = Join-Path (Split-Path -Parent $FFmpegBin) $notice.source
            if (Test-Path -LiteralPath $sourceNotice -PathType Leaf) {
                $item = Get-Item -LiteralPath $sourceNotice
                if ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
                    throw ('Redirected FFmpeg notice refused: ' + $sourceNotice)
                }
                $targetNotice = Join-Path $localTools $notice.target
                $sourceHash = (Get-FileHash -LiteralPath $sourceNotice -Algorithm SHA256).Hash
                Copy-Item -LiteralPath $sourceNotice -Destination $targetNotice
                if ((Get-FileHash -LiteralPath $targetNotice -Algorithm SHA256).Hash -ne $sourceHash) {
                    throw ('FFmpeg notice copy verification failed: ' + $notice.source)
                }
            }
        }
        'Private development runtime; do not redistribute without matching source, notices and license review.' |
            Set-Content -LiteralPath (Join-Path $localTools 'README.txt') -Encoding UTF8
        & $Python tools/runtime_provenance.py $localTools
        if ($LASTEXITCODE -ne 0) { throw 'Private runtime provenance inspection failed.' }
        $env:PATH = (Join-Path $env:SystemRoot 'System32') + ';' + $env:SystemRoot
        foreach ($name in @('ffmpeg.exe','ffprobe.exe','ffplay.exe')) {
            if (Get-Command $name -CommandType Application -ErrorAction SilentlyContinue) {
                throw ('External media executable visible during isolated test: ' + $name)
            }
        }
    } else {
        New-Item -ItemType Directory -Path $localTools -Force | Out-Null
        if ($untruncBundled) {
            'Untrunc CLI and its pinned runtime dependencies are bundled here. FFmpeg, ffprobe and ffplay remain external.' |
                Set-Content -LiteralPath (Join-Path $localTools 'README.txt') -Encoding UTF8
        } else {
            'Local matching FFmpeg and ffprobe binaries may be placed here; FFplay is optional. No third-party media binaries included in this development artifact.' |
                Set-Content -LiteralPath (Join-Path $localTools 'README.txt') -Encoding UTF8
        }
    }
    if ($untruncBundled) {
        & $Python tools/stage_untrunc.py $UntruncBin $localTools $UntruncSource $UntruncLicense
        if ($LASTEXITCODE -ne 0) { throw 'Pinned Untrunc staging failed.' }
        $untruncExe = Join-Path $localTools 'untrunc.exe'
        $untruncHelp = (& $Python -c "import subprocess,sys; p=subprocess.run([sys.argv[1], '-h'],capture_output=True,text=True); print(p.stdout+p.stderr); print('exit code:',p.returncode)" $untruncExe | Out-String)
        if ($untruncHelp -notmatch '(?i)(usage|reference|broken|help)') {
            throw 'Bundled Untrunc did not load or return its CLI help.'
        }
        Write-Host 'Pinned Untrunc CLI loaded with adjacent dependencies.'
        $beforeUntruncTestPath = $env:PATH
        try {
            if ($bundled) {
                $env:PATH = $localTools + ';' + (Join-Path $env:SystemRoot 'System32') + ';' + $env:SystemRoot
            } else {
                $env:PATH = $localTools + ';' + $env:PATH
            }
            & $Python -m unittest discover -s tests -p test_untrunc_integration.py -v
            if ($LASTEXITCODE -ne 0) { throw 'Real Untrunc synthetic repair integration failed.' }
        } finally { $env:PATH = $beforeUntruncTestPath }
        Write-Host 'Real Untrunc synthetic missing-moov repair PASS; both inputs remained unchanged.'
    }

    # Keep compiler intermediates out of the signed-off inventory and the FFmpeg evidence.
    if ($NativeThumbnails) {
        $compileDir = Join-Path $root ('build/thumbnail-' + [Guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $compileDir -ErrorAction Stop | Out-Null
        $runtimePath = $env:PATH
        Push-Location -LiteralPath $compileDir
        try {
            $env:PATH = $savedPath
            & (Join-Path $PSScriptRoot 'build-thumbnail.cmd')
            if ($LASTEXITCODE -ne 0) { throw 'Native thumbnail compilation failed.' }
            $dll = Join-Path $compileDir 'MediaThumbnail.dll'
            $target = Join-Path $localTools 'MediaThumbnail.dll'
            [IO.File]::Copy($dll, $target, $false)
            if ((Get-FileHash -LiteralPath $dll).Hash -ne (Get-FileHash -LiteralPath $target).Hash) {
                throw 'Native thumbnail DLL copy mismatch.'
            }
        } finally {
            Pop-Location
            $env:PATH = $runtimePath
        }
        $samples = foreach ($extension in @('f4v','mxf','rm','rmvb')) {
            $sample = Join-Path $compileDir ('sample.' + $extension)
            $codec = @{f4v='libx264';mxf='mpeg2video';rm='rv10';rmvb='rv10'}[$extension]
            $format = if ($extension -eq 'rmvb') { 'rm' } else { $extension }
            & (Join-Path $localTools 'ffmpeg.exe') -v error -nostdin -n -f lavfi -i 'testsrc2=size=720x576:rate=25' -t 1 -c:v $codec -threads 2 -f $format $sample
            if ($LASTEXITCODE -ne 0) { throw "Cannot create thumbnail fixture $extension" }
            $sample
        }
        & $Python -E tools/check_thumbnail_provider.py $target @samples
        if ($LASTEXITCODE -ne 0) { throw 'Native thumbnail smoke failed.' }
    }
    # Execute the actual frozen app, not the source interpreter.
    $report = Join-Path ([System.IO.Path]::GetTempPath()) ('media-toolkit-frozen-' + [Guid]::NewGuid().ToString('N') + '.json')
    try {
        $p = Start-Process -FilePath $exe -ArgumentList @('--doctor', ('"' + $report + '"'), 'Economic') -PassThru -Wait
        if ($p.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $report -PathType Leaf)) {
            throw ('Frozen diagnostic failed (exit ' + $p.ExitCode + ').')
        }
        $r = Get-Content -LiteralPath $report -Raw | ConvertFrom-Json
        if (-not $r.ready -or -not $r.system.frozen -or $r.smoke.frames -ne 50 -or $r.smoke.status -ne 'pass') {
            throw 'Frozen diagnostic result is not a verified synthetic CPU pass.'
        }
        if ($r.scalar_smoke.status -ne 'pass' -or $r.scalar_smoke.frames -ne 20 -or $r.scalar_smoke.legacy_cpu_emulated) {
            throw 'Frozen scalar-dispatch smoke failed.'
        }
        Write-Host ('Frozen scalar-dispatch PASS; seconds: ' + $r.scalar_smoke.seconds)
        if ($bundled) {
            foreach ($name in @('ffmpeg','ffprobe','ffplay')) {
                $tool = $r.tools.$name
                $expected = Join-Path $localTools ($name + '.exe')
                if (-not $tool.available -or -not [string]::Equals([System.IO.Path]::GetFullPath($tool.path), $expected, [System.StringComparison]::OrdinalIgnoreCase)) {
                    throw ('Frozen diagnostic did not use bundled tool: ' + $name)
                }
            }
            Write-Host 'Bundled FFmpeg/FFprobe/FFplay resolved without external PATH.'
        }
        Write-Host ('Frozen diagnostic PASS; encode+verify seconds: ' + $r.smoke.encode_and_verify_seconds)
    } finally {
        if (Test-Path -LiteralPath $report -PathType Leaf) { Remove-Item -LiteralPath $report }
    }
    # Exercise core operations through the installed runtime, not only the doctor.
    $acceptance = Join-Path ([System.IO.Path]::GetTempPath()) ('media-toolkit-acceptance-' + [Guid]::NewGuid().ToString('N') + '.json')
    try {
        $p = Start-Process -FilePath $exe -ArgumentList @('--acceptance', ('"' + $acceptance + '"'), 'Economic') -PassThru -Wait
        if (-not (Test-Path -LiteralPath $acceptance -PathType Leaf)) { throw 'Frozen acceptance report missing.' }
        $r = Get-Content -LiteralPath $acceptance -Raw | ConvertFrom-Json
        $r.checks | ConvertTo-Json -Depth 4 | Write-Host
        if ($p.ExitCode -ne 0 -or -not $r.ready -or -not $r.frozen -or $r.checks.Count -ne 11) { throw 'Frozen acceptance smoke failed.' }
        Write-Host 'Frozen media acceptance smoke PASS (thumbnail may require manual verification).'
    } finally {
        if (Test-Path -LiteralPath $acceptance -PathType Leaf) { Remove-Item -LiteralPath $acceptance }
    }
    $comparison = Join-Path ([System.IO.Path]::GetTempPath()) ('media-toolkit-profiles-' + [Guid]::NewGuid().ToString('N') + '.json')
    try {
        $p = Start-Process -FilePath $exe -ArgumentList @('--compare-profiles', ('"' + $comparison + '"'), '1') -PassThru -Wait
        if (-not (Test-Path -LiteralPath $comparison -PathType Leaf)) { throw 'Frozen profile comparison report missing.' }
        $r = Get-Content -LiteralPath $comparison -Raw | ConvertFrom-Json
        if ($p.ExitCode -ne 0 -or -not $r.ready -or -not $r.frozen -or $r.results.Count -ne 3) { throw 'Frozen profile comparison smoke failed.' }
        foreach ($profile in @('Economic','Echilibrat','Maxim')) {
            if (-not ($r.results | Where-Object { $_.profile -eq $profile -and $_.ready })) {
                throw ('Frozen profile comparison missing a passing result: ' + $profile)
            }
        }
        Write-Host 'Frozen three-profile Full HD smoke PASS.'
    } finally {
        if (Test-Path -LiteralPath $comparison -PathType Leaf) { Remove-Item -LiteralPath $comparison }
    }
    $env:PATH = $savedPath
    $files = @(Get-ChildItem -LiteralPath $bundle -Recurse -File | Sort-Object FullName | ForEach-Object {
        [ordered]@{
            path = $_.FullName.Substring($bundle.Length + 1).Replace('\','/')
            bytes = $_.Length
            sha256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        }
    })
    $commit = (& git rev-parse HEAD)
    if ($LASTEXITCODE -ne 0) { throw 'Git commit unavailable.' }
    $manifest = [ordered]@{
        schema = 1
        artifact = 'development-not-release'
        commit = [string]$commit
        ffmpeg_included = $bundled
        frozen_doctor = 'pass'
        files = $files
    }
    $manifest | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $bundle 'manifest.sha256.json') -Encoding UTF8
    & $Python -m media_toolkit --verify-package-strict $bundle
    if ($LASTEXITCODE -ne 0) { throw 'Package manifest verification failed.' }
    if ($env:GITHUB_ACTIONS -eq 'true' -and -not $bundled) {
        # Verify the same offline assembly path as the owner. The staged
        # binaries and the resulting bundle stay outside artifact directories.
        $work = Join-Path $env:RUNNER_TEMP ('mt-private-' + [Guid]::NewGuid().ToString('N'))
        $runtime = Join-Path $work 'bin'
        New-Item -ItemType Directory -Path $work | Out-Null
        $sourceBin = & $Python -c "from pathlib import Path; from media_toolkit.engine import find_tool; print(Path(find_tool('ffmpeg')).parent)"
        if ($LASTEXITCODE -ne 0) { throw 'CI runtime unavailable' }
        & $Python tools/stage_ffmpeg.py $sourceBin $runtime
        if ($LASTEXITCODE -ne 0) { throw 'CI runtime staging failed' }
        & $Python tools/runtime_provenance.py $runtime
        if ($LASTEXITCODE -ne 0) { throw 'CI evidence failed' }
        & (Join-Path $bundle 'prepare-private.ps1') -FFmpegBin $runtime -Provenance (Join-Path $runtime 'runtime-provenance.json') -OutputFolder (Join-Path $work 'Private build')
    }
    if ($OwnerRelease) {
        & (Join-Path $PSScriptRoot 'promote-windows.ps1') -Bundle $bundle -Python $Python -DesktopDirectory $DesktopDirectory -PreviousTarget $PreviousTarget
    }
    Write-Host ('Development bundle (not release): ' + $bundle)
} finally { $env:PATH = $savedPath; Pop-Location }
