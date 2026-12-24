param(
    [string]$Registry = "registry/sources.csv",
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$registryPath = Join-Path $projectRoot $Registry
$manifestPath = Join-Path $projectRoot "manifests/download_manifest.csv"
$userAgent = "ON-MentalHealth-GIS-Research/0.1 (public-data acquisition)"

if (-not (Test-Path -LiteralPath $registryPath)) {
    throw "Source registry not found: $registryPath"
}

$sources = Import-Csv -LiteralPath $registryPath | Where-Object access_mode -eq "automatic"
$records = [System.Collections.Generic.List[object]]::new()

foreach ($source in $sources) {
    $destination = Join-Path $projectRoot $source.relative_path
    $destinationDirectory = Split-Path -Parent $destination
    New-Item -ItemType Directory -Force -Path $destinationDirectory | Out-Null

    if ((Test-Path -LiteralPath $destination) -and -not $Force) {
        $status = "existing"
    } else {
        Write-Host "Downloading $($source.source_id)..."
        try {
            Invoke-WebRequest -Uri $source.url -OutFile $destination -UserAgent $userAgent -MaximumRedirection 10
            $status = "downloaded"
        } catch {
            $status = "failed"
            Write-Warning "$($source.source_id): $($_.Exception.Message)"
        }
    }

    if (Test-Path -LiteralPath $destination) {
        $file = Get-Item -LiteralPath $destination
        $hash = (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash.ToLowerInvariant()
        $bytes = $file.Length
    } else {
        $hash = ""
        $bytes = 0
    }

    $records.Add([pscustomobject]@{
        source_id = $source.source_id
        status = $status
        retrieved_utc = [DateTime]::UtcNow.ToString("o")
        bytes = $bytes
        sha256 = $hash
        relative_path = $source.relative_path
        url = $source.url
    })
}

New-Item -ItemType Directory -Force -Path (Split-Path -Parent $manifestPath) | Out-Null
$records | Export-Csv -LiteralPath $manifestPath -NoTypeInformation -Encoding utf8
$records | Format-Table source_id, status, bytes, relative_path -AutoSize

