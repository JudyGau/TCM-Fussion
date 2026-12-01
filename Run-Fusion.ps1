<#
.SYNOPSIS
在终端启动单图或多图显微鉴别。
.DESCRIPTION
输入一个图像文件或同一样品的图像目录。单图和无清单目录使用临时 SHA256 清单。
目录已有 input_proof.json 时按该清单选图和排序。
调用正式 multi-view 入口创建新任务。可用 -DryRun 只做本地预检。
.EXAMPLE
.\Run-Fusion.ps1 -DryRun
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string] $InputPath,
    [switch] $DryRun,
    [string] $APython,
    [string] $Subject,
    [string] $Purpose,
    [string] $OutputRoot
)

$ErrorActionPreference = 'Stop'

if (-not $InputPath) { $InputPath = Read-Host '输入单张图像的路径，或同一样品的图像目录' }
$InputPath = $InputPath.Trim()
if ($InputPath -match '^(["\x27])(.+)\1$') { $InputPath = $Matches[2] }
if ([string]::IsNullOrWhiteSpace($InputPath)) { throw '请输入图像文件或目录的路径。' }

$inputItem = Get-Item -LiteralPath $InputPath
$imageExtensions = @('.jpg', '.jpeg', '.png', '.tif', '.tiff', '.bmp')
if (-not $inputItem.PSIsContainer -and $inputItem.Extension -notin $imageExtensions) {
    throw "不支持的图像扩展名 $($inputItem.Extension)。"
}
$sourceDir = if ($inputItem.PSIsContainer) { $inputItem.FullName } else { $inputItem.DirectoryName }

$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw '项目缺少 .venv\Scripts\python.exe。' }
$aInterpreter = if ($APython) {
    $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($APython)
} elseif ($env:TCM_A_PYTHON) {
    [IO.Path]::Combine($PSScriptRoot, $env:TCM_A_PYTHON)
} else {
    Join-Path $PSScriptRoot '.venv\vision\Scripts\python.exe'
}
if (-not (Test-Path -LiteralPath $aInterpreter -PathType Leaf)) {
    throw "找不到 Plan A 解释器 $aInterpreter。可通过 -APython 指定。"
}

$manifestPath = Join-Path $sourceDir 'input_proof.json'
$temporaryManifest = $null
try {
    if (-not $inputItem.PSIsContainer -or -not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
        $images = @(
            if ($inputItem.PSIsContainer) {
                Get-ChildItem -LiteralPath $sourceDir -File |
                    Where-Object { $_.Extension -in $imageExtensions } |
                    Sort-Object -Property Name
            } else {
                $inputItem
            }
        )
        if ($images.Count -eq 0) { throw '输入目录中没有支持的图像文件。' }
        $views = @(
            foreach ($image in $images) {
                $sha256 = (Get-FileHash -LiteralPath $image.FullName -Algorithm SHA256).Hash
                @{ path = $image.Name; sha256 = $sha256.ToLowerInvariant() }
            }
        )
        $temporaryManifest = [IO.Path]::GetTempFileName()
        $manifestPath = $temporaryManifest
        $manifestJson = ConvertTo-Json -InputObject @{ views = $views } -Depth 3
        [IO.File]::WriteAllText($manifestPath, $manifestJson, [Text.UTF8Encoding]::new($false))
    }

    $runArgs = @('-B', '-X', 'utf8', '-m', 'TCM_Fusion.cli.main', 'multi-view',
                 '--source-dir', $sourceDir, '--manifest', $manifestPath, '--a-python', $aInterpreter)
    if ($Subject) { $runArgs += @('--subject', $Subject) }
    if ($Purpose) { $runArgs += @('--purpose', $Purpose) }
    if ($OutputRoot) {
        $resolvedOutputRoot = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputRoot)
        $runArgs += @('--output-root', $resolvedOutputRoot)
    }
    if ($DryRun) { $runArgs += '--dry-run' }

    Push-Location -LiteralPath $PSScriptRoot
    try {
        $PSNativeCommandUseErrorActionPreference = $false
        & $python @runArgs
        $runExitCode = $LASTEXITCODE
    } finally {
        Pop-Location
    }
} finally {
    if ($temporaryManifest) { Remove-Item -LiteralPath $temporaryManifest -Force -ErrorAction SilentlyContinue }
}
exit $runExitCode
