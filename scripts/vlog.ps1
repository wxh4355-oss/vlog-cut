# Run without changing the caller's working directory or global settings.
$ErrorActionPreference = 'Stop'
$python = if ($env:VLOG_PYTHON) { $env:VLOG_PYTHON }
          elseif (Get-Command python -ErrorAction SilentlyContinue) { (Get-Command python).Source }
          else { (Get-Command python3).Source }
& $python -B -X utf8 (Join-Path $PSScriptRoot 'vlog.py') @args
exit $LASTEXITCODE
