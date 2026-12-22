# Renders narration lines with the Windows built-in speech engine (free, offline).
# Called by audio.py with a JSON list of {text, out}.
param(
    [Parameter(Mandatory = $true)][string]$Jobs,
    [string]$Voice = "Microsoft David Desktop",
    [int]$Rate = 0
)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try { $synth.SelectVoice($Voice) } catch { Write-Warning "Voice '$Voice' not found; using default." }
$synth.Rate = $Rate
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(44100, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$items = Get-Content -LiteralPath $Jobs -Raw -Encoding UTF8 | ConvertFrom-Json
foreach ($item in $items) {
    $synth.SetOutputToWaveFile($item.out, $fmt)
    $synth.Speak($item.text)
}
$synth.SetOutputToNull()
$synth.Dispose()
