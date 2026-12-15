param(
    [string]$Clip1c = "",
    [string]$Output = "",
    [string]$Frontend = "",
    [string]$Ffmpeg = ""
)

# Assemble the final 90-second case 13 defense video from:
#   - real frontend screencast: 0-65 s campaign / journal / KPI
#   - real P1 1C clip:         20 s, inserted at 65 s
#   - closing KPI screen:      remaining ~5 s
#
# The 1C screen is NEVER generated or replaced here. If the clip is missing,
# the script stops with a blocker instead of producing a fake demo.mp4.
#
# Usage (from anywhere):
#   powershell -ExecutionPolicy Bypass -File docs\defense\video\tools\assemble-demo.ps1
#   powershell -ExecutionPolicy Bypass -File ... -Clip1c "C:\path\p1-1c.mp4"
#
# Requirements:
#   - frontend video (build with record-demo.mjs + build-video.mjs)
#   - real 1C clip from P1, at least 19.5 s, 16:9 preferred, 1080p preferred
#   - ffmpeg (tools/node_modules/ffmpeg-static/ffmpeg.exe or PATH)

$ErrorActionPreference = "Stop"
$ToolsDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VideoDir = Split-Path -Parent $ToolsDir
$RepoRoot = Resolve-Path (Join-Path $VideoDir "..\..\..")

if (-not $Frontend) { $Frontend = Join-Path $VideoDir "demo-frontend-1080p-silent.mp4" }
if (-not $Clip1c) { $Clip1c = Join-Path $VideoDir "1c\p1-1c.mp4" }
if (-not $Output) { $Output = Join-Path $VideoDir "demo.mp4" }

if (-not $Ffmpeg) {
    $static = Join-Path $ToolsDir "node_modules\ffmpeg-static\ffmpeg.exe"
    if (Test-Path $static) { $Ffmpeg = $static } else { $Ffmpeg = "ffmpeg" }
}

function Fail([string]$Message, [int]$Code = 1) {
    Write-Host ""
    Write-Host "ОШИБКА: $Message" -ForegroundColor Red
    exit $Code
}

function Get-FfmpegText([string[]]$FfmpegArgs) {
    # Windows PowerShell 5.1 turns native stderr into terminating errors when
    # $ErrorActionPreference is Stop; ffmpeg writes its input info to stderr.
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        return (& $Ffmpeg @FfmpegArgs 2>&1 | Out-String)
    } finally {
        $ErrorActionPreference = $previous
    }
}

function Get-DurationSeconds([string]$File) {
    $probe = Get-FfmpegText @("-hide_banner", "-i", $File)
    $m = [regex]::Match($probe, "Duration:\s*(\d+):(\d+):([\d.]+)")
    if (-not $m.Success) { return $null }
    return [double]$m.Groups[1].Value * 3600 + [double]$m.Groups[2].Value * 60 + [double]$m.Groups[3].Value
}

if (-not (Test-Path $Frontend)) {
    Fail "Нет frontend-видео: $Frontend. Сначала выполните: node tools\record-demo.mjs (или node tools\build-video.mjs при наличии .recording)."
}
if (-not (Test-Path $Clip1c)) {
    Write-Host ""
    Write-Host "БЛОКЕР: нет реального клипа 1С от P1." -ForegroundColor Yellow
    Write-Host "Ожидаемый файл: $Clip1c"
    Write-Host "demo.mp4 НЕ создан: экран 1С не подменяется и не генерируется."
    Write-Host "Передайте P1/Артёму требования из docs/defense/video/1c/README.md; после получения клипа повторите запуск."
    exit 2
}

$frontendDuration = Get-DurationSeconds $Frontend
$clipDuration = Get-DurationSeconds $Clip1c
if (-not $frontendDuration) { Fail "Не удалось прочитать длительность frontend-видео." }
if (-not $clipDuration) { Fail "Не удалось прочитать длительность клипа 1С." }
if ([math]::Abs($frontendDuration - 70) -gt 0.6) {
    Fail ("Frontend-видео должно быть ~70 с (фактически {0:N2} с). Пересоберите build-video.mjs." -f $frontendDuration)
}
if ($clipDuration -lt 19.5) {
    Fail ("Клип 1С слишком короткий: {0:N2} с. Нужен реальный фрагмент не короче 20 с; искусственно растягивать/замедлять экран 1С нельзя." -f $clipDuration)
}
if ($clipDuration -gt 20.5) {
    Write-Host ("Клип 1С: {0:N2} с — будет взят фрагмент 0–20 с." -f $clipDuration) -ForegroundColor Yellow
}

Write-Host "Сборка demo.mp4..."
Write-Host ("  frontend: {0} ({1:N2} с)" -f $Frontend, $frontendDuration)
Write-Host ("  1С:       {0} ({1:N2} с, берём 0–20 с)" -f $Clip1c, $clipDuration)
Write-Host ("  результат: {0}" -f $Output)

# A: 0-65 s frontend; B: real 1C clip 0-20 s scaled/padded to 1080p; C: closing 65 s-end (~5 s).
# Audio is intentionally dropped: the defense video is silent by request.
$filter = "[0:v]trim=start=0:end=65,setpts=PTS-STARTPTS,fps=30,scale=1920:1080:flags=lanczos,setsar=1[a];" +
          "[1:v]trim=start=0:end=20,setpts=PTS-STARTPTS,fps=30,scale=1920:1080:flags=lanczos:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1[b];" +
          "[0:v]trim=start=65,setpts=PTS-STARTPTS,fps=30,scale=1920:1080:flags=lanczos,setsar=1[c];" +
          "[a][b][c]concat=n=3:v=1:a=0[v]"

$encodeOutput = Get-FfmpegText @("-y", "-hide_banner", "-loglevel", "error", "-i", $Frontend, "-i", $Clip1c, "-filter_complex", $filter, "-map", "[v]", "-an",
    "-c:v", "libx264", "-preset", "slow", "-crf", "21", "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p",
    "-movflags", "+faststart", "-r", "30", $Output)
if ($LASTEXITCODE -ne 0) {
    Write-Host $encodeOutput
    Fail "ffmpeg завершился с ошибкой."
}

$outDuration = Get-DurationSeconds $Output
$probe = Get-FfmpegText @("-hide_banner", "-i", $Output)
if ($outDuration -lt 88.5 -or $outDuration -gt 90.8) {
    Fail ("Итоговое demo.mp4 имеет длительность {0:N2} с; ожидалось 85–90 с (цель 89.9 с)." -f $outDuration)
}
if ($probe -notmatch "Video: h264" -or $probe -notmatch "1920x1080") {
    Fail "Итоговый файл не H.264 1920x1080."
}
if ($probe -match "Audio:") {
    Fail "В итоговом файле есть звук; по требованию видео без звука."
}
Write-Host ""
Write-Host ("ГОТОВО: {0}" -f $Output) -ForegroundColor Green
Write-Host ("  Длительность: {0:N2} с; H.264 High, 1920x1080, 30 fps; без звука." -f $outDuration)
Write-Host "  Проверьте воспроизведение офлайн и соответствие клипа 1С реальным данным (99 sent / 1 failed / 0 queued, 99.0%)."
exit 0
