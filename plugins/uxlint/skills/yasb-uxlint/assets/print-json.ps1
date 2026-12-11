# Stands in for an addon's PowerShell script: prints fake-output.json from the same folder and ignores its arguments,
# so the real script, and whatever it would change, never runs
Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $PSScriptRoot 'fake-output.json')
