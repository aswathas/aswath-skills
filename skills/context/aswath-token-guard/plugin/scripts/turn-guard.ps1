param([string]$Harness = 'minimax')
# Windows wrapper for the shared turn guard. stdout is the deny channel.
if (-not $Harness) { $Harness = $args[0] }
if (-not $Harness) { $Harness = 'minimax' }
$script = Join-Path $HOME '.agents\skills-active\aswath-token-guard\plugin\scripts\turn-guard.py'
$payload = [Console]::In.ReadToEnd()
$tmp = [System.IO.Path]::GetTempFileName()
[System.IO.File]::WriteAllText($tmp, $payload)
try {
  Get-Content -Raw $tmp | & python $script $Harness
} catch { }
finally {
  Remove-Item $tmp -Force -ErrorAction SilentlyContinue
}
exit 0
