param([string]$ServerUrl, [string]$ClientBaseUrl)
& (Join-Path $PSScriptRoot 'install.bat') $ServerUrl $ClientBaseUrl
exit $LASTEXITCODE
