[Windows.Media.Ocr.OcrEngine, Windows.Foundation.Diagnostics, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation.Diagnostics, ContentType = WindowsRuntime] | Out-Null
[Windows.Storage.StorageFile, Windows.Foundation.Diagnostics, ContentType = WindowsRuntime] | Out-Null

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$imgPath = (Resolve-Path "current_screen_retainers.png").Path
$fileTask = [Windows.Storage.StorageFile]::GetFileFromPathAsync($imgPath)
while (-not $fileTask.IsCompleted) { Start-Sleep -Milliseconds 10 }
$file = $fileTask.GetResults()

$streamTask = $file.OpenAsync([Windows.Storage.FileAccessMode]::Read)
while (-not $streamTask.IsCompleted) { Start-Sleep -Milliseconds 10 }
$stream = $streamTask.GetResults()

$decoderTask = [Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)
while (-not $decoderTask.IsCompleted) { Start-Sleep -Milliseconds 10 }
$decoder = $decoderTask.GetResults()

$bmpTask = $decoder.GetSoftwareBitmapAsync()
while (-not $bmpTask.IsCompleted) { Start-Sleep -Milliseconds 10 }
$softwareBmp = $bmpTask.GetResults()

$ocrTask = $engine.RecognizeAsync($softwareBmp)
while (-not $ocrTask.IsCompleted) { Start-Sleep -Milliseconds 10 }
$ocrResult = $ocrTask.GetResults()

$lines = @()
foreach ($l in $ocrResult.Lines) {
    $lines += $l.Text
}

Set-Content -Path "screen_ocr_result.txt" -Value $lines -Encoding UTF8
Write-Output "OCR SUCCESS: $($lines.Count) lines found."
$lines | Select-Object -First 30
