[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0, ValueFromPipeline = $true, ValueFromPipelineByPropertyName = $true)]
    [Alias('FullName')]
    [string]$ScpFile,

    [switch]$IncludePcode,

    [string]$Python = 'python'
)

begin {
    $ErrorActionPreference = 'Stop'
    $scriptDir = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }

    $scp2img   = Join-Path $scriptDir 'rx50_scp2img.py'
    $extract   = Join-Path $scriptDir 'rx50_os8_extract.py'
    $decompile = Join-Path $scriptDir 'brts_decompile.py'

    foreach ($s in @($scp2img, $extract, $decompile)) {
        if (-not (Test-Path -LiteralPath $s)) {
            throw "Required script not found: $s"
        }
    }
}

process {
    if (-not (Test-Path -LiteralPath $ScpFile)) {
        Write-Error "SCP file not found: $ScpFile"
        return
    }

    $item          = Get-Item -LiteralPath (Resolve-Path -LiteralPath $ScpFile)
    $baseName      = $item.BaseName
    $parentDir     = $item.DirectoryName
    $imgFile       = Join-Path $parentDir "$baseName.img"
    $extractDir    = Join-Path $parentDir "${baseName}_extracted"
    $rawDir        = Join-Path $extractDir 'raw'
    $decompiledDir = Join-Path $extractDir 'decompiled'

    Write-Host "=== Processing: $($item.Name) ===" -ForegroundColor Cyan

    Write-Host "[1/3] Converting SCP -> $imgFile" -ForegroundColor Yellow
    & $Python $scp2img $item.FullName $imgFile
    if ($LASTEXITCODE -ne 0) { throw "rx50_scp2img.py failed (exit code $LASTEXITCODE)" }

    Write-Host "[2/3] Extracting OS/8 files -> $extractDir" -ForegroundColor Yellow
    & $Python $extract $imgFile -o $extractDir
    if ($LASTEXITCODE -ne 0) { throw "rx50_os8_extract.py failed (exit code $LASTEXITCODE)" }

    Write-Host "[3/3] Decompiling BASIC .SV & .SI files -> $decompiledDir" -ForegroundColor Yellow
    $decompileArgs = @($decompile, $rawDir, '-o', $decompiledDir)
    if ($IncludePcode) { $decompileArgs += '--pcode' }
    & $Python @decompileArgs
    if ($LASTEXITCODE -ne 0) { throw "brts_decompile.py failed (exit code $LASTEXITCODE)" }

    Write-Host "Done: $extractDir`n" -ForegroundColor Green
}