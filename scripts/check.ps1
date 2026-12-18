param([string]$Exe = 'D:\EDA-V4\lceda-pro\lceda-pro.exe')
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
$scriptPath = Join-Path $PSScriptRoot '..\mentor.py'
& py -3 -X utf8 $scriptPath --exe $Exe doctor
exit $LASTEXITCODE
