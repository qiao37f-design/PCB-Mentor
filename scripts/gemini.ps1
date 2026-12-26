param(
    [switch]$Live,
    [ValidateSet('google','bridge')][string]$Via='google',
    [ValidateSet('M01','M02','M03','M04','M05','M06')][string]$Sample='M01',
    [string]$Model=$env:GEMINI_MODEL
)
$ErrorActionPreference='Stop'
$entry=Join-Path $PSScriptRoot '..\mentor.py'
if (-not $Live) {
    & py -3 -X utf8 $entry gemini selftest
    exit $LASTEXITCODE
}
if ($Model -ne 'gemini-3.5-flash-lite' -and $Model -notmatch '^gemini-[0-9]+(\.[0-9]+)?-pro(-preview(-[0-9-]+)?|-[0-9]{3})?$') {
    throw 'Specify a supported model id using -Model before using -Live.'
}
$name=if ($Via -eq 'google') {'GEMINI_API_KEY'} else {'BRIDGE_API_KEY'}
$temporary=-not [Environment]::GetEnvironmentVariable($name,'Process')
try {
    if ($temporary) {
        $key=Read-Host -AsSecureString -Prompt $name
        [Environment]::SetEnvironmentVariable($name,[Net.NetworkCredential]::new('',$key).Password,'Process')
    }
    & py -3 -X utf8 $entry gemini verify --sample $Sample --via $Via --model $Model --live
    $result=$LASTEXITCODE
} finally {
    if ($temporary) {
        [Environment]::SetEnvironmentVariable($name,$null,'Process')
        if ($key) {$key.Dispose()}
    }
}
exit $result
