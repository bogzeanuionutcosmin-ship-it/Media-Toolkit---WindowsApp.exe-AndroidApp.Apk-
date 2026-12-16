# Run from a trusted development artifact. No downloads or global changes.
param(
    [Parameter(Mandatory=$true)][string]$FFmpegBin,
    [Parameter(Mandatory=$true)][string]$Provenance,
    [Parameter(Mandatory=$true)][string]$OutputFolder
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'Windows required' }
$bin = (Resolve-Path -LiteralPath $FFmpegBin).Path
$report = (Resolve-Path -LiteralPath $Provenance).Path
$bundle = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputFolder)
$dev = Join-Path $PSScriptRoot 'MediaToolkit.exe'
function Invoke-MediaToolkitCheck([string]$Executable, [string[]]$Parameters) {
    $quoted = @($Parameters | ForEach-Object { '"' + $_ + '"' })
    $p = Start-Process -FilePath $Executable -ArgumentList $quoted -PassThru -Wait
    if ($p.ExitCode -ne 0) { throw ('Failed: ' + $Parameters[0] + ' (check paths, runtime hashes and reports)') }
}
Invoke-MediaToolkitCheck $dev @('--assemble-private', $bin, $report, $bundle)
Invoke-MediaToolkitCheck $dev @('--verify-package-strict', $bundle)
$exe = Join-Path $bundle 'MediaToolkit.exe'
$reports = $bundle + '-checks-' + [Guid]::NewGuid().ToString('N')
New-Item -Path $reports -ItemType Directory -ErrorAction Stop | Out-Null
Write-Host "Local reports: $reports"
$hardware = [ordered]@{
    cpu = @(Get-CimInstance Win32_Processor | Select-Object Name, NumberOfCores, NumberOfLogicalProcessors)
    memory = (Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory
    gpu = @(Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion, AdapterRAM)
    windows = (Get-CimInstance Win32_OperatingSystem | Select-Object Caption, Version, OSArchitecture)
}
$hardware | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $reports 'hardware.json') -Encoding UTF8
$oldPath = $env:PATH
try {
    $env:PATH = (Join-Path $env:SystemRoot 'System32') + ';' + $env:SystemRoot
    foreach ($test in @('doctor','acceptance','target-load')) {
        $json = Join-Path $reports ($test + '.json')
        Invoke-MediaToolkitCheck $exe @(('--' + $test), $json, 'Echilibrat')
        $r = Get-Content -Raw -LiteralPath $json | ConvertFrom-Json
        if (-not $r.ready) { throw "Failed: $test" }
        if ($test -eq 'doctor') {
            if ($r.scalar_smoke.status -ne 'pass') { throw 'Scalar smoke failed' }
            foreach ($tool in @('ffmpeg','ffprobe','ffplay')) {
                $expected = Join-Path $bundle ("tools\" + $tool + '.exe')
                if ($r.tools.$tool.path -ne $expected) { throw "Incorrect tool: $tool" }
            }
        }
        Write-Host "PASS $test"
    }
} finally { $env:PATH = $oldPath }
Write-Host "Private build: $bundle"
