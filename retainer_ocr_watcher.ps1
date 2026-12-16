# ==============================================================================
# FF14 リテイナー＆チョコボかばん 超高速・最適化常駐OCRウォッチャー (ハイパースキャン版 v2.0)
# 【リテイナー個別名・本名の高精度自動追尾 ＆ チャット/itemsearch完全連動】
# ==============================================================================

Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms

[Windows.Media.Ocr.OcrEngine, Windows.Foundation.Diagnostics, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation.Diagnostics, ContentType = WindowsRuntime] | Out-Null

$ocrEngine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if (-not $ocrEngine) {
    Write-Host "OCR Engine Initialization Failed" -ForegroundColor Red
    exit 1
}

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "FF14 Retainer Inventory & Ledger Hyper Watcher v2.0" -ForegroundColor Green
Write-Host "Language: $($ocrEngine.RecognizerLanguage.LanguageTag)" -ForegroundColor Gray
Write-Host "Mode: Dual-Track (Retainer Inventory Header + Chat /itemsearch Result)" -ForegroundColor Yellow
Write-Host "Output: retainer_inventory.json, retainer_inventory.js, item_ledger.json" -ForegroundColor Cyan
Write-Host "Press Ctrl + C to exit." -ForegroundColor Gray
Write-Host "==========================================================" -ForegroundColor Cyan

$dbFile = "retainer_inventory.json"
$ledgerFile = "item_ledger.json"
$logDir = "assets\retainer_logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

$inventoryDb = @{}
$auditTrail = [System.Collections.ArrayList]@()
if (Test-Path $ledgerFile) {
    try {
        $rawLedger = Get-Content $ledgerFile -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($rawLedger.audit_trail) {
            foreach ($at in $rawLedger.audit_trail) {
                $auditTrail.Add($at) | Out-Null
            }
        }
    } catch {}
}

if (Test-Path $dbFile) {
    try {
        $raw = Get-Content $dbFile -Raw -Encoding UTF8 | ConvertFrom-Json
        foreach ($prop in $raw.psobject.Properties) {
            $inventoryDb[$prop.Name] = $prop.Value
        }
    } catch {}
}

# 既知のリテイナー名キャッシュ（以前チャットで検知された名前などをプリセット）
$knownRetainers = [System.Collections.Generic.HashSet[string]]::new()
$knownRetainers.Add("チョコボかばん") | Out-Null
$knownRetainers.Add("Ishgard retainer") | Out-Null
$knownRetainers.Add("A'shtola") | Out-Null
$knownRetainers.Add("Moniku") | Out-Null

foreach ($k in $inventoryDb.Keys) {
    $knownRetainers.Add($k) | Out-Null
}

# ----------------------------------------------------
# GC納品・消失アイテム・軍票照合用キャッシュ＆重複防止デデュプリケーター
# ----------------------------------------------------
$supplyCache = @{}      # [int]$seals -> [string]$itemName (調達任務リストで見た軍票数 -> アイテム名)
$processedEvents = [System.Collections.Generic.HashSet[string]]::new() # 重複登録防止キー
$lastPlayerInventorySnapshot = @{} # 前回のかばんスナップショット (アイテム名 -> 個数)


function Await-Task($task) {
    while (-not $task.IsCompleted) {
        Start-Sleep -Milliseconds 5
    }
    return $task.GetResults()
}

function Invoke-HighPrecisionOcr($bmp) {
    $scaledW = [Math]::Min($bmp.Width * 2, 3840)
    $scaledH = [Math]::Min($bmp.Height * 2, 2160)
    $scaledBmp = New-Object System.Drawing.Bitmap($scaledW, $scaledH)
    $g = [System.Drawing.Graphics]::FromImage($scaledBmp)
    $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
    $g.DrawImage($bmp, 0, 0, $scaledW, $scaledH)
    $g.Dispose()

    $ms = New-Object System.IO.MemoryStream
    $scaledBmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
    $scaledBmp.Dispose()
    $bytes = $ms.ToArray()
    $ms.Dispose()

    $randStream = [Windows.Storage.Streams.RandomAccessStream]::new()
    $writer = [Windows.Storage.Streams.DataWriter]::new($randStream)
    $writer.WriteBytes($bytes)
    $writer.StoreAsync() | Out-Null

    $decoder = Await-Task ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($randStream))
    $softwareBmp = Await-Task ($decoder.GetSoftwareBitmapAsync())
    $ocrResult = Await-Task ($ocrEngine.RecognizeAsync($softwareBmp))

    $lines = @()
    foreach ($line in $ocrResult.Lines) {
        $lines += $line.Text
    }
    return ($lines -join "`n")
}

$lastScreenHash = ""
$lastTargetName = "リテイナー1"
$fullScanCounter = 0

while ($true) {
    Start-Sleep -Milliseconds 200
    $fullScanCounter++

    try {
        $targetBmp = $null
        $isClipboard = $false

        # 1. クリップボード画像検知
        if ([System.Windows.Forms.Clipboard]::ContainsImage()) {
            $clipImg = [System.Windows.Forms.Clipboard]::GetImage()
            if ($clipImg) {
                $targetBmp = $clipImg
                $isClipboard = $true
                [System.Windows.Forms.Clipboard]::Clear()
            }
        }

        # 2. 画面キャプチャ（1秒に1回全画面、それ以外はマウス周辺）
        $bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
        $mousePos = [System.Windows.Forms.Cursor]::Position
        $doFullScreen = ($fullScanCounter % 5 -eq 0) -or $isClipboard

        if (-not $targetBmp) {
            if ($doFullScreen) {
                $targetBmp = New-Object System.Drawing.Bitmap($bounds.Width, $bounds.Height)
                $g = [System.Drawing.Graphics]::FromImage($targetBmp)
                $g.CopyFromScreen($bounds.X, $bounds.Y, 0, 0, $bounds.Size)
                $g.Dispose()
            } else {
                $cropW = 640
                $cropH = 420
                $cropX = [Math]::Max(0, [Math]::Min($bounds.Width - $cropW, $mousePos.X - 60))
                $cropY = [Math]::Max(0, [Math]::Min($bounds.Height - $cropH, $mousePos.Y - 160))
                $targetBmp = New-Object System.Drawing.Bitmap($cropW, $cropH)
                $g = [System.Drawing.Graphics]::FromImage($targetBmp)
                $g.CopyFromScreen($cropX, $cropY, 0, 0, (New-Object System.Drawing.Size($cropW, $cropH)))
                $g.Dispose()
            }
        }

        $ms = New-Object System.IO.MemoryStream
        $targetBmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
        $bytes = $ms.ToArray()
        $ms.Dispose()
        $hash = [BitConverter]::ToString([System.Security.Cryptography.MD5]::Create().ComputeHash($bytes))

        if ($hash -ne $lastScreenHash) {
            $ocrText = Invoke-HighPrecisionOcr $targetBmp
            $lines = $ocrText -split "`n"

            # ----------------------------------------------------
            # A. リテイナー本名・ヘッダーの高精度識別
            # ----------------------------------------------------
            # 1. 既知のリテイナー名が画面内（タイトルバー、ダイアログ、選択メニュー等）に含まれているか
            foreach ($known in $knownRetainers) {
                if ($ocrText.Contains($known)) {
                    $lastTargetName = $known
                    break
                }
            }

            # 2. FF14公式ウィンドウUIパターンからの名前抽出
            # パターンA: "〇〇の所持品 [ブロック1]" / "〇〇の所持品"
            if ($ocrText -match "([A-Za-z0-9'_\-\sぁ-んァ-ヶー一-龠]+?)の所持品") {
                $extracted = $matches[1].Trim()
                if ($extracted.Length -ge 2 -and -not ($extracted -match "自分|プレイヤー|チョコボ|キャラクター|マイ")) {
                    $lastTargetName = $extracted
                    $knownRetainers.Add($lastTargetName) | Out-Null
                    Write-Host "[Retainer-Detected] Active Retainer: $lastTargetName" -ForegroundColor Yellow
                }
            }
            # パターンB: リテイナー雇用・選択メニューリスト "リテイナー: 〇〇 (Lv...)" または "〇〇 (所持ギル:...)"
            elseif ($ocrText -match "(?:リテイナー|Retainer)[:：\s]+([A-Za-z0-9'_\-\sぁ-んァ-ヶー一-龠]{2,20})") {
                $extracted = $matches[1].Trim()
                if ($extracted.Length -ge 2 -and -not ($extracted -match "ベル|リスト|メニュー|選択|呼び出し")) {
                    $lastTargetName = $extracted
                    $knownRetainers.Add($lastTargetName) | Out-Null
                    Write-Host "[Retainer-List] Selected Retainer: $lastTargetName" -ForegroundColor Yellow
                }
            }
            # パターンC: "〇〇の所持金" / "〇〇への預け入れ" / "〇〇から引き出し"
            elseif ($ocrText -match "([A-Za-z0-9'_\-\sぁ-んァ-ヶー一-龠]{2,20})(?:の所持金|への預け入れ|から引き出し)") {
                $extracted = $matches[1].Trim()
                if ($extracted.Length -ge 2 -and -not ($extracted -match "自分|プレイヤー|チョコボ")) {
                    $lastTargetName = $extracted
                    $knownRetainers.Add($lastTargetName) | Out-Null
                    Write-Host "[Retainer-Action] Active Retainer: $lastTargetName" -ForegroundColor Yellow
                }
            }
            elseif ($ocrText -match "(?:チョコボかばん|チョコボ|Chocobo)") {
                $lastTargetName = "チョコボかばん"
            }

            # ----------------------------------------------------
            # B. チャット欄 /itemsearch 結果の自動追尾・パース
            # ----------------------------------------------------
            # 例: "Ishgard retainerの所持品ブロック2に 1個あります。"
            #     "A'shtolaの所持品ブロック4に 57個あります。"
            #     "合計77個見つかりました。"
            for ($i = 0; $i -lt $lines.Count; $i++) {
                $line = $lines[$i].Trim()
                if ($line -match "([A-Za-z0-9'_\-\sぁ-んァ-ヶー一-龠]+?)の所持品(?:ブロック\d)?に\s*(\d+)個あります") {
                    $rName = $matches[1].Trim()
                    $qCount = [int]$matches[2]
                    $knownRetainers.Add($rName) | Out-Null

                    # 1〜3行上にアイテム名があるか確認
                    $foundItemName = ""
                    for ($k = [Math]::Max(0, $i - 3); $k -lt $i; $k++) {
                        if ($lines[$k] -match "(.+?)の所持状況を確認します") {
                            $foundItemName = $matches[1].Replace("□", "").Trim()
                            break
                        }
                    }

                    if ($foundItemName -and $rName) {
                        # インベントリDBに即座に居場所と個数を反映
                        if (-not $inventoryDb.ContainsKey($rName)) {
                            $inventoryDb[$rName] = @()
                        }
                        $list = [System.Collections.ArrayList]@($inventoryDb[$rName])
                        $existing = $list | Where-Object { $_.name -eq $foundItemName }
                        if ($existing) {
                            $existing.qty = $qCount
                            $existing.time = (Get-Date -Format "yyyy/MM/dd HH:mm:ss")
                        } else {
                            $list.Add(@{ name = $foundItemName; qty = $qCount; time = (Get-Date -Format "yyyy/MM/dd HH:mm:ss") }) | Out-Null
                        }
                        $inventoryDb[$rName] = $list
                        Write-Host "[Chat-Hit] $foundItemName x$qCount in $rName recorded!" -ForegroundColor Cyan
                    }
                }
            }

            # ----------------------------------------------------
            # B-2. GC納品・消失・店売り・破棄のハイブリッド判定（3重計上防止）
            # ----------------------------------------------------
            # 1. 画面上に調達任務/納品リストが開いている場合、軍票とアイテム名を事前照合キャッシュ
            # 例: "カザナル・ヒーラーリング ... 軍票 1,840" または "ウコギ材 ... 450"
            for ($i = 0; $i -lt $lines.Count; $i++) {
                $l = $lines[$i].Trim()
                if ($l -match "(.+?)[\s\t]+(?:軍票|獲得軍票|Seals)[:：\s]*([0-9,]+)") {
                    $sItem = $matches[1].Trim()
                    $sSeals = [int]($matches[2].Replace(",", ""))
                    if ($sItem.Length -ge 2 -and $sSeals -gt 0) {
                        $supplyCache[$sSeals] = $sItem
                    }
                }
            }

            # 2. チャットログから消失イベントを感知
            for ($i = 0; $i -lt $lines.Count; $i++) {
                $l = $lines[$i].Trim()
                $nowTimestamp = (Get-Date -Format "yyyy-MM-dd HH:mm")

                # (案1) GC納品（軍票獲得チャット）: "軍票 1,840 を手に入れた。"
                if ($l -match "(?:軍票|獲得軍票|グランドカンパニー軍票)[:：\s]*([0-9,]+)\s*(?:を)?(?:手に入れた|獲得しました)") {
                    $earnedSeals = [int]($matches[1].Replace(",", ""))
                    $dedupKey = "GC_SEALS_${earnedSeals}_${nowTimestamp}"

                    if (-not $processedEvents.Contains($dedupKey)) {
                        $processedEvents.Add($dedupKey) | Out-Null

                        # 事前キャッシュからアイテム名を逆引き
                        $matchedItem = ""
                        if ($supplyCache.ContainsKey($earnedSeals)) {
                            $matchedItem = $supplyCache[$earnedSeals]
                        }

                        # もしリストキャッシュにない場合、直近で減ったアイテム（差分）から逆引き
                        if (-not $matchedItem -and $lastLostItemName) {
                            $matchedItem = $lastLostItemName
                        }

                        if ($matchedItem) {
                            Write-Host "[GC-Deliver] $matchedItem 納品完了 (軍票 $earnedSeals 獲得)" -ForegroundColor Green
                            # 監査ログ追記
                            $auditTrail.Insert(0, @{
                                time = (Get-Date -Format "yyyy-MM-dd HH:mm:ss")
                                type = "DELIVER"
                                item = $matchedItem
                                qty = 1
                                reward_type = "軍票"
                                reward_value = $earnedSeals
                                note = "グランドカンパニー調達任務納品 (獲得: 軍票 $earnedSeals)"
                            })
                            # インベントリDBから該当アイテムを減算・消失処理
                            foreach ($rK in $inventoryDb.Keys) {
                                $list = [System.Collections.ArrayList]@($inventoryDb[$rK])
                                $it = $list | Where-Object { $_.name -eq $matchedItem }
                                if ($it) {
                                    $it.qty = [Math]::Max(0, $it.qty - 1)
                                    if ($it.qty -eq 0) { $list.Remove($it) | Out-Null }
                                    $inventoryDb[$rK] = $list
                                    break
                                }
                            }
                        }
                    }
                }

                # (案3) 店売り: "〇〇を 〇〇ギルで売却しました。"
                elseif ($l -match "(.+?)を\s*([0-9,]+)\s*ギルで売却しました") {
                    $soldItem = $matches[1].Trim()
                    $soldGil = [int]($matches[2].Replace(",", ""))
                    $dedupKey = "SELL_${soldItem}_${soldGil}_${nowTimestamp}"

                    if (-not $processedEvents.Contains($dedupKey)) {
                        $processedEvents.Add($dedupKey) | Out-Null
                        Write-Host "[Shop-Sell] $soldItem 売却 ($soldGil G)" -ForegroundColor Yellow
                        # 監査ログ追記
                        $auditTrail.Insert(0, @{
                            time = (Get-Date -Format "yyyy-MM-dd HH:mm:ss")
                            type = "SELL"
                            item = $soldItem
                            qty = 1
                            reward_type = "ギル"
                            reward_value = $soldGil
                            note = "ショップ店売り売却 (受取: +$soldGil G)"
                        })
                        foreach ($rK in $inventoryDb.Keys) {
                            $list = [System.Collections.ArrayList]@($inventoryDb[$rK])
                            $it = $list | Where-Object { $_.name -eq $soldItem }
                            if ($it) {
                                $it.qty = [Math]::Max(0, $it.qty - 1)
                                if ($it.qty -eq 0) { $list.Remove($it) | Out-Null }
                                $inventoryDb[$rK] = $list
                                break
                            }
                        }
                    }
                }

                # (案3) 破棄（捨てる）: "〇〇を捨てました。"
                elseif ($l -match "(.+?)を捨てました") {
                    $dumpedItem = $matches[1].Trim()
                    $dedupKey = "DISCARD_${dumpedItem}_${nowTimestamp}"

                    if (-not $processedEvents.Contains($dedupKey)) {
                        $processedEvents.Add($dedupKey) | Out-Null
                        Write-Host "[Discard] $dumpedItem 破棄確認" -ForegroundColor Magenta
                        # 監査ログ追記
                        $auditTrail.Insert(0, @{
                            time = (Get-Date -Format "yyyy-MM-dd HH:mm:ss")
                            type = "DISCARD"
                            item = $dumpedItem
                            qty = 1
                            reward_type = "なし"
                            reward_value = 0
                            note = "所持品から破棄（捨てた）"
                        })
                        foreach ($rK in $inventoryDb.Keys) {
                            $list = [System.Collections.ArrayList]@($inventoryDb[$rK])
                            $it = $list | Where-Object { $_.name -eq $dumpedItem }
                            if ($it) {
                                $it.qty = [Math]::Max(0, $it.qty - 1)
                                if ($it.qty -eq 0) { $list.Remove($it) | Out-Null }
                                $inventoryDb[$rK] = $list
                                break
                            }
                        }
                    }
                }
            }

            # ----------------------------------------------------
            # C. マウスホバー・画面内のアイテムスキャン
            # ----------------------------------------------------
            $itemsFound = @()
            foreach ($l in $lines) {
                $l = $l.Trim()
                if ($l.Length -lt 2) { continue }

                # パターン1: "アイテム名 x99" または "アイテム名 99個"
                if ($l -match "^(.+?)[\s\t]+(?:x|×)?(\d+)(?:個)?$") {
                    $iName = $matches[1].Trim()
                    $qty = [int]$matches[2]
                    if ($iName.Length -ge 2 -and -not ($iName -match "所持品|ページ|ギル|クリスタル|レベル|RANK|クラス|アイテムレベル")) {
                        $itemsFound += @{ name = $iName; qty = $qty; time = (Get-Date -Format "yyyy/MM/dd HH:mm:ss") }
                    }
                }
                # パターン2: ツールチップポップアップのタイトル行（トリプルトライアドカード、素材など）
                elseif ($l.Length -ge 2 -and $l.Length -le 35 -and -not ($l -match "所持品|リテイナー|ギル|HQ|NQ|マーケット|アイテムレベル|装備可能|売却価格|耐久度|精密度|収集価値|マテリア|クラフター|ギャザラー|ブロック|確認します")) {
                    $itemsFound += @{ name = $l; qty = 1; time = (Get-Date -Format "yyyy/MM/dd HH:mm:ss") }
                }
            }

            if ($itemsFound.Count -gt 0) {
                $lastScreenHash = $hash

                $currentList = @()
                if ($inventoryDb.ContainsKey($lastTargetName)) {
                    $currentList = [System.Collections.ArrayList]@($inventoryDb[$lastTargetName])
                } else {
                    $currentList = [System.Collections.ArrayList]@()
                }

                $updatedAny = $false
                foreach ($newItem in $itemsFound) {
                    $existing = $currentList | Where-Object { $_.name -eq $newItem.name }
                    if ($existing) {
                        if ($newItem.qty -gt 1 -or -not $existing.qty) {
                            $existing.qty = $newItem.qty
                            $existing.time = $newItem.time
                            $updatedAny = $true
                        }
                    } else {
                        $currentList.Add($newItem) | Out-Null
                        $updatedAny = $true
                    }
                }

                if ($updatedAny) {
                    $inventoryDb[$lastTargetName] = $currentList
                }
            }

            # DB保存 & Web Live同期
            $json = $inventoryDb | ConvertTo-Json -Depth 5
            [System.IO.File]::WriteAllText($dbFile, $json, [System.Text.Encoding]::UTF8)
            $jsCode = "window.__RETAINER_DATA__ = " + $json + ";"
            [System.IO.File]::WriteAllText("retainer_inventory.js", $jsCode, [System.Text.Encoding]::UTF8)

            # 所持品台帳 (item_ledger.json) の自動上書き・現在位置マッピング更新
            $itemMap = @{}
            foreach ($rName in $inventoryDb.Keys) {
                foreach ($it in $inventoryDb[$rName]) {
                    $iName = $it.name
                    if (-not $itemMap.ContainsKey($iName)) {
                        $itemMap[$iName] = @{ total = 0; holders = @{}; last_updated = (Get-Date -Format "yyyy-MM-dd HH:mm:ss") }
                    }
                    $itemMap[$iName].holders[$rName] = $it.qty
                    $itemMap[$iName].total += $it.qty
                }
            }
            # 監査履歴を最大100件に維持
            $trimmedAudit = @($auditTrail | Select-Object -First 100)
            $ledgerData = @{
                audit_trail = $trimmedAudit
                current_inventory_map = $itemMap
                last_updated = (Get-Date -Format "yyyy-MM-dd HH:mm:ss")
            }
            $ledgerJson = $ledgerData | ConvertTo-Json -Depth 5
            [System.IO.File]::WriteAllText($ledgerFile, $ledgerJson, [System.Text.Encoding]::UTF8)
        }

        $targetBmp.Dispose()
    } catch {}
}
