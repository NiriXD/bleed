$ErrorActionPreference = 'Stop'
$repo = 'NiriXD/bleed'
$api = 'https://api.github.com/repos/' + $repo + '/releases/latest'
$release = Invoke-RestMethod -Uri $api -Headers @{ 'User-Agent' = 'bleed-quick-launch' }
$asset = @($release.assets | Where-Object { $_.name -match '^bleed\.exe$' })[0]
if (-not $asset) { $asset = @($release.assets | Where-Object { $_.name -match '\.exe$' })[0] }
if (-not $asset) { throw 'No executable asset was found in the latest release.' }
$target = Join-Path $env:TEMP 'bleed.exe'
Write-Host ('Downloading ' + $asset.name + ' (' + [math]::Round($asset.size / 1MB, 1) + ' MB)...')
Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $target
Start-Process -FilePath $target -Verb RunAs
