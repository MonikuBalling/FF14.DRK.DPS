Add-Type -AssemblyName System.Drawing
[Windows.Media.Ocr.OcrEngine, Windows.Foundation.Diagnostics, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation.Diagnostics, ContentType = WindowsRuntime] | Out-Null

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$imgPath = (Resolve-Path "current_screen_retainers.png").Path
$bytes = [System.IO.File]::ReadAllBytes($imgPath)

$randStream = [Windows.Storage.Streams.RandomAccessStream]::new()
$writer = [Windows.Storage.Streams.DataWriter]::new($randStream)
$writer.WriteBytes($bytes)
$writer.StoreAsync().GetAwaiter().GetResult() | Out-Null

$decoder = [Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($randStream).GetAwaiter().GetResult()
$softwareBmp = $decoder.GetSoftwareBitmapAsync().GetAwaiter().GetResult()
$ocrResult = $engine.RecognizeAsync($softwareBmp).GetAwaiter().GetResult()

$lines = @()
foreach ($line in $ocrResult.Lines) {
    $lines += $line.Text
}

Set-Content -Path "screen_ocr_result.txt" -Value $lines -Encoding UTF8
Write-Output "Extracted $($lines.Count) lines."
