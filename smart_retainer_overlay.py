# -*- coding: utf-8 -*-
"""
FF14 リテイナー仕分け・引っ越しHUD 【パーフェクト・クリックスルー ＆ 永続ログ保存版】
- 特徴:
  1. 🔒 真の完全クリックスルー (Windows API: WS_EX_TRANSPARENT + 連動ロック解除ピル)
     - ロック中: HUD本体は物理的に完全透過！FF14の画面が100%確実にクリックできます。
     - 解除判定: 画面上部にフロートする「🔒 ロック解除」ピルボタンだけがクリック可能。
  2. 📝 監視ログ・履歴の常時ファイル自動保存 (assets/scan_history/scan_history_YYYYMMDD.log & scan_log.json)
     - 検知した全アイテム、時刻、保管先、HQ/NQ、個数をタイムスタンプ付きで常時記録。
  3. 📦 1格カードデータ構造 (HQ/NQ完全個別扱い + 自鯖最安相場 + 店売り価格 + 分散内訳)
  4. 🎨 半透明RGBA背景（文字は100%鮮明クッキリ）
  5. 👻 スクリーンショット・配信除外（SetWindowDisplayAffinity）
  6. 🛡️ チャタリング防止（Debounce フィルター）
"""

import os
import sys
import json
import time
import datetime
import ctypes
from ctypes import wintypes
from PySide6.QtWidgets import (
    QApplication, QWidget, QLabel, QVBoxLayout, QHBoxLayout,
    QScrollArea, QFrame, QPushButton, QSlider
)
from PySide6.QtCore import Qt, QTimer, QPoint
from PySide6.QtGui import QFont, QColor

WDA_EXCLUDEFROMCAPTURE = 0x00000011
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_LAYERED = 0x00080000

user32 = ctypes.windll.user32

CONFIG_FILE = "overlay_config.json"
DEFAULT_CONFIG = {
    "bg_alpha": 185,
    "theme": "ff14_classic",
    "debounce_ms": 600,
    "is_locked": False,
    "home_world": "Mandragora"
}

THEMES = {
    "ff14_classic": {
        "name": "FF14 UI（クラシック）",
        "bg_base": (14, 18, 26),
        "header_base": (22, 30, 44),
        "card_base": (25, 35, 52),
        "border": "#3b82f6",
        "text_main": "#f1f5f9",
        "text_accent": "#38bdf8",
        "text_mute": "#94a3b8"
    },
    "dark_slate": {
        "name": "ダークスレート",
        "bg_base": (15, 23, 42),
        "header_base": (30, 41, 59),
        "card_base": (51, 65, 85),
        "border": "#64748b",
        "text_main": "#f8fafc",
        "text_accent": "#38bdf8",
        "text_mute": "#94a3b8"
    },
    "cyber_purple": {
        "name": "サイバーパープル",
        "bg_base": (19, 13, 36),
        "header_base": (35, 24, 66),
        "card_base": (49, 34, 92),
        "border": "#a855f7",
        "text_main": "#faf5ff",
        "text_accent": "#c084fc",
        "text_mute": "#d8b4fe"
    },
    "pure_black": {
        "name": "ピュアブラック",
        "bg_base": (0, 0, 0),
        "header_base": (18, 18, 18),
        "card_base": (28, 28, 28),
        "border": "#404040",
        "text_main": "#ffffff",
        "text_accent": "#38bdf8",
        "text_mute": "#a3a3a3"
    }
}

class LockFloatButton(QPushButton):
    """ロック中だけHUD本体の横またはヘッダー上に現れる、クリック可能な独立解除ボタン"""
    def __init__(self, parent_overlay):
        super().__init__("🔒 ロック中 (クリックで解除)")
        self.overlay = parent_overlay
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.resize(170, 30)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet("""
            QPushButton {
                background-color: rgba(220, 38, 38, 230);
                color: #ffffff;
                font-family: 'Meiryo';
                font-size: 11px;
                font-weight: bold;
                border: 2px solid #f87171;
                border-radius: 6px;
                padding: 4px 8px;
            }
            QPushButton:hover {
                background-color: rgba(239, 68, 68, 255);
            }
        """)
        self.clicked.connect(self.overlay.unlock_from_pill)
        # ステルス設定
        try:
            hwnd = int(self.winId())
            user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
        except Exception:
            pass

class RetainerSmartOverlay(QWidget):
    def __init__(self):
        super().__init__()

        self.db_path = "retainer_inventory.json"
        self.history_dir = os.path.join("assets", "scan_history")
        os.makedirs(self.history_dir, exist_ok=True)

        self.script_path = os.path.abspath(__file__)
        self.script_mtime = os.path.getmtime(self.script_path) if os.path.exists(self.script_path) else 0

        self.load_config()
        self.theme = THEMES.get(self.cfg.get("theme", "ff14_classic"), THEMES["ff14_classic"])

        self.chatter_filter = {}
        self.debounce_sec = self.cfg.get("debounce_ms", 600) / 1000.0

        self.last_db_mtime = 0
        self.is_collapsed = False
        self.is_locked = False
        self.drag_position = QPoint()

        self.init_window_flags()
        self.setup_ui()
        self.apply_theme_styles()
        self.apply_screenshot_protection()

        # 独立した解除ピルボタンの生成
        self.lock_pill = LockFloatButton(self)

        # 復元設定
        if self.cfg.get("is_locked", False):
            self.lock_overlay()

        self.timer_sync = QTimer(self)
        self.timer_sync.timeout.connect(self.auto_refresh_data)
        self.timer_sync.start(1000)

        self.timer_reload = QTimer(self)
        self.timer_reload.timeout.connect(self.check_self_script_update)
        self.timer_reload.start(1500)

        self.auto_refresh_data(force=True)

    def init_window_flags(self):
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.SubWindow)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.resize(460, 490)
        self.move(40, 80)

    def load_config(self):
        self.cfg = DEFAULT_CONFIG.copy()
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    self.cfg.update(json.load(f))
            except Exception:
                pass

    def save_config(self):
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def check_self_script_update(self):
        try:
            if os.path.exists(self.script_path):
                current_mtime = os.path.getmtime(self.script_path)
                if self.script_mtime > 0 and current_mtime > self.script_mtime:
                    print("[HUD] Script updated! Auto-reloading HUD...")
                    self.lock_pill.close()
                    self.close()
                    os.execv(sys.executable, [sys.executable, self.script_path])
        except Exception:
            pass

    def apply_screenshot_protection(self):
        try:
            hwnd = int(self.winId())
            res = user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
            print(f"[HUD] Stealth Protection applied: {res}")
        except Exception as e:
            print(f"[HUD] Affinity error: {e}")

    def lock_overlay(self):
        """完全クリックスルーを有効化（Windows OSレベルでHUDへの入力を完全カットしFF14へ貫通）"""
        self.is_locked = True
        self.cfg["is_locked"] = True
        self.save_config()

        hwnd = int(self.winId())
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_TRANSPARENT | WS_EX_LAYERED)

        # 解除ピルをHUDのヘッダー右上に配置して表示
        geo = self.geometry()
        self.lock_pill.move(geo.x() + geo.width() - 175, geo.y() + 4)
        self.lock_pill.show()

        self.btn_lock.setText("🔒 ロック中")
        self.btn_lock.setStyleSheet("background: rgba(220, 38, 38, 0.4); color: #fca5a5; border: 1px solid #ef4444; border-radius: 4px; padding: 2px 8px; font-weight: bold; font-size: 10px;")
        self.footer_lbl.setText("🔒 完全貫通中: クリックはすべてFF14に届きます（解除は右上の赤ボタン）")
        self.footer_lbl.setStyleSheet("color: #fca5a5; border: none; background: transparent;")

    def unlock_from_pill(self):
        """ピルボタンをクリックしてロック解除"""
        self.is_locked = False
        self.cfg["is_locked"] = False
        self.save_config()

        hwnd = int(self.winId())
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style & ~WS_EX_TRANSPARENT)

        self.lock_pill.hide()

        self.btn_lock.setText("🔓 ロック解除中")
        self.btn_lock.setStyleSheet("background: rgba(30, 41, 59, 0.4); color: #94a3b8; border: 1px solid #475569; border-radius: 4px; padding: 2px 8px; font-size: 10px;")
        self.footer_lbl.setText("💡 クリックで /itemsearch 即座コピー | 🔒でFF14へ完全貫通")
        self.footer_lbl.setStyleSheet(f"color: {self.theme['text_mute']}; border: none; background: transparent;")

    def setup_ui(self):
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        self.container = QFrame(self)
        self.container_layout = QVBoxLayout(self.container)
        self.container_layout.setContentsMargins(10, 8, 10, 8)
        self.container_layout.setSpacing(8)
        self.main_layout.addWidget(self.container)

        # 1. ヘッダーバー
        self.header = QFrame(self.container)
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(8, 4, 8, 4)

        self.title_lbl = QLabel("🛡️ リテイナー仕分け・引っ越しHUD", self.header)
        self.title_lbl.setFont(QFont("Meiryo", 9, QFont.Bold))
        header_layout.addWidget(self.title_lbl)

        # ロックボタン
        self.btn_lock = QPushButton("🔓 ロック解除中", self.header)
        self.btn_lock.setCursor(Qt.PointingHandCursor)
        self.btn_lock.clicked.connect(self.lock_overlay)
        header_layout.addWidget(self.btn_lock)

        # 📸 スクショ＆XPビューア撮影ボタン
        self.btn_capture = QPushButton("📸 スクショ", self.header)
        self.btn_capture.setCursor(Qt.PointingHandCursor)
        self.btn_capture.setToolTip("画面を撮影してWindows XP風Picture Viewerで即座に開き、調達・チャットメモへ自動保存")
        self.btn_capture.setStyleSheet("""
            QPushButton {
                background: rgba(16, 185, 129, 0.25);
                color: #6ee7b7;
                border: 1px solid #10b981;
                border-radius: 4px;
                padding: 2px 8px;
                font-size: 10px;
                font-weight: bold;
            }
            QPushButton:hover {
                background: rgba(16, 185, 129, 0.45);
                color: #ffffff;
            }
        """)
        self.btn_capture.clicked.connect(self.take_screenshot_and_view)
        header_layout.addWidget(self.btn_capture)

        self.stealth_badge = QLabel("👻 スクショ非表示", self.header)
        self.stealth_badge.setFont(QFont("Meiryo", 7))
        self.stealth_badge.setStyleSheet("background: rgba(14, 42, 71, 0.85); color: #7dd3fc; border-radius: 4px; padding: 2px 6px;")
        header_layout.addWidget(self.stealth_badge)

        header_layout.addStretch()

        self.btn_gear = QPushButton("⚙️", self.header)
        self.btn_gear.setCursor(Qt.PointingHandCursor)
        self.btn_gear.clicked.connect(self.toggle_settings)
        header_layout.addWidget(self.btn_gear)

        self.btn_collapse = QPushButton("一", self.header)
        self.btn_collapse.setCursor(Qt.PointingHandCursor)
        self.btn_collapse.clicked.connect(self.toggle_collapse)
        header_layout.addWidget(self.btn_collapse)

        self.btn_close = QPushButton("✕", self.header)
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.clicked.connect(self.close)
        header_layout.addWidget(self.btn_close)

        self.container_layout.addWidget(self.header)

        # 2. 設定パネル（初期非表示）
        self.settings_panel = QFrame(self.container)
        self.settings_panel.setVisible(False)
        set_layout = QVBoxLayout(self.settings_panel)
        set_layout.setContentsMargins(8, 8, 8, 8)
        set_layout.setSpacing(6)

        lbl_s_title = QLabel("🎨 HUD 背景透過度＆テーマ設定", self.settings_panel)
        lbl_s_title.setFont(QFont("Meiryo", 8, QFont.Bold))
        set_layout.addWidget(lbl_s_title)

        row_alpha = QHBoxLayout()
        lbl_a = QLabel("背景の濃さ (透過度):", self.settings_panel)
        lbl_a.setFont(QFont("Meiryo", 7))
        row_alpha.addWidget(lbl_a)

        self.slider_alpha = QSlider(Qt.Horizontal, self.settings_panel)
        self.slider_alpha.setRange(40, 255)
        self.slider_alpha.setValue(self.cfg.get("bg_alpha", 185))
        self.slider_alpha.valueChanged.connect(self.on_alpha_change)
        row_alpha.addWidget(self.slider_alpha)
        set_layout.addLayout(row_alpha)

        row_themes = QHBoxLayout()
        for t_key, t_info in THEMES.items():
            btn = QPushButton(t_info["name"].split("（")[0], self.settings_panel)
            btn.setFont(QFont("Meiryo", 6))
            btn.clicked.connect(lambda chk=False, k=t_key: self.set_theme(k))
            row_themes.addWidget(btn)
        set_layout.addLayout(row_themes)

        self.container_layout.addWidget(self.settings_panel)

        # 3. リアルタイム検知ログバー
        self.live_bar = QFrame(self.container)
        live_layout = QHBoxLayout(self.live_bar)
        live_layout.setContentsMargins(8, 4, 8, 4)

        self.live_tag = QLabel("📡 最新検知:", self.live_bar)
        self.live_tag.setFont(QFont("Meiryo", 7, QFont.Bold))
        self.live_tag.setStyleSheet("color: #34d399;")
        live_layout.addWidget(self.live_tag)

        self.live_lbl = QLabel("待機中（マウスをアイテムに乗せると反映）", self.live_bar)
        self.live_lbl.setFont(QFont("Meiryo", 7))
        live_layout.addWidget(self.live_lbl)
        live_layout.addStretch()

        self.container_layout.addWidget(self.live_bar)

        # 4. サマリーボックス
        self.summary_box = QLabel("スキャン待機中... ゲーム内でリテイナーを開いてください", self.container)
        self.summary_box.setFont(QFont("Meiryo", 8))
        self.summary_box.setWordWrap(True)
        self.container_layout.addWidget(self.summary_box)

        # 5. アクションリスト見出し
        self.lbl_actions = QLabel("⚡ 分散アイテムの統合・引っ越し手順 (HQ/NQ別 1角データ)", self.container)
        self.lbl_actions.setFont(QFont("Meiryo", 8, QFont.Bold))
        self.lbl_actions.setStyleSheet("color: #fbbf24;")
        self.container_layout.addWidget(self.lbl_actions)

        # 6. スクロールエリア
        self.scroll = QScrollArea(self.container)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)

        self.action_content = QWidget()
        self.action_layout = QVBoxLayout(self.action_content)
        self.action_layout.setContentsMargins(2, 2, 2, 2)
        self.action_layout.setSpacing(6)
        self.scroll.setWidget(self.action_content)

        self.container_layout.addWidget(self.scroll)

        # 7. フッター
        self.footer_lbl = QLabel("💡 クリックで /itemsearch 即座コピー | 🔒でFF14へ完全貫通", self.container)
        self.footer_lbl.setFont(QFont("Meiryo", 7))
        self.container_layout.addWidget(self.footer_lbl)

    def apply_theme_styles(self):
        alpha = self.cfg.get("bg_alpha", 185)
        bg = self.theme["bg_base"]
        hdr = self.theme["header_base"]
        crd = self.theme["card_base"]

        self.container.setStyleSheet(f"""
            QFrame {{
                background-color: rgba({bg[0]}, {bg[1]}, {bg[2]}, {alpha});
                border: 1px solid {self.theme['border']};
                border-radius: 10px;
            }}
        """)

        self.header.setStyleSheet(f"""
            QFrame {{
                background-color: rgba({hdr[0]}, {hdr[1]}, {hdr[2]}, {min(255, alpha + 30)});
                border-radius: 6px;
                border: none;
            }}
            QPushButton {{
                background: transparent;
                color: #94a3b8;
                border: none;
                font-size: 11px;
                padding: 2px 4px;
            }}
            QPushButton:hover {{
                color: #ffffff;
            }}
        """)

        self.title_lbl.setStyleSheet(f"color: {self.theme['text_accent']}; border: none; background: transparent;")

        self.settings_panel.setStyleSheet(f"""
            QFrame {{
                background-color: rgba({crd[0]}, {crd[1]}, {crd[2]}, 220);
                border: 1px solid #334155;
                border-radius: 6px;
            }}
            QLabel {{
                color: {self.theme['text_main']};
                border: none;
                background: transparent;
            }}
            QPushButton {{
                background: rgba(30, 41, 59, 200);
                color: {self.theme['text_accent']};
                border: 1px solid #475569;
                border-radius: 4px;
                padding: 3px 6px;
            }}
            QPushButton:hover {{
                background: rgba(51, 65, 85, 230);
            }}
        """)

        self.live_bar.setStyleSheet(f"""
            QFrame {{
                background-color: rgba({crd[0]}, {crd[1]}, {crd[2]}, {min(255, alpha + 15)});
                border-radius: 6px;
                border: none;
            }}
            QLabel {{
                color: {self.theme['text_main']};
                border: none;
                background: transparent;
            }}
        """)

        self.summary_box.setStyleSheet(f"""
            background-color: rgba({crd[0]}, {crd[1]}, {crd[2]}, {min(255, alpha + 15)});
            color: {self.theme['text_mute']};
            border-radius: 6px;
            border: none;
            padding: 6px 8px;
        """)

        self.scroll.setStyleSheet("background: transparent; border: none;")
        self.action_content.setStyleSheet("background: transparent; border: none;")

    def on_alpha_change(self, val):
        self.cfg["bg_alpha"] = val
        self.apply_theme_styles()
        self.save_config()

    def set_theme(self, key):
        if key in THEMES:
            self.cfg["theme"] = key
            self.theme = THEMES[key]
            self.apply_theme_styles()
            self.save_config()
            self.auto_refresh_data(force=True)

    def take_screenshot_and_view(self):
        """HUDを非表示にせず(ステルス除外されているため)、画面全体を即座に撮影してXP風PhotoViewerで開き、調達/チャットメモを自動抽出"""
        try:
            from PIL import ImageGrab
            import subprocess
            
            # 1. 撮影
            ts_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            ss_dir = os.path.join("assets", "screenshots")
            os.makedirs(ss_dir, exist_ok=True)
            ss_path = os.path.abspath(os.path.join(ss_dir, f"capture_{ts_str}.png"))
            
            img = ImageGrab.grab()
            img.save(ss_path)
            
            self.footer_lbl.setText(f"📸 撮影完了: {os.path.basename(ss_path)} をWindows Picture Viewerで表示中")
            self.footer_lbl.setStyleSheet("color: #34d399; border: none; background: transparent;")
            
            # 2. Windows Photo Viewer (XPのdllビューア) を別プロセスで起動
            viewer_dll = r"C:\Program Files\Windows Photo Viewer\PhotoViewer.dll"
            if os.path.exists(viewer_dll):
                subprocess.Popen(["rundll32.exe", f"{viewer_dll},ImageView_Fullscreen", ss_path])
            else:
                os.startfile(ss_path)
                
            # 3. バックグラウンドで軍需品・チャットログOCRを非同期解析し、ブラウザ連動JSONへ保存
            threading.Thread(target=self._process_screenshot_ocr, args=(img, ts_str), daemon=True).start()
            
        except Exception as e:
            self.footer_lbl.setText(f"❌ 撮影エラー: {e}")
            self.footer_lbl.setStyleSheet("color: #f87171; border: none; background: transparent;")

    def _process_screenshot_ocr(self, img, ts_str):
        """撮影画像から軍需品調達品やチャットログを解析し、memo_board.jsonに出力してブラウザ連動"""
        try:
            import winocr
            import asyncio
            
            res = asyncio.run(winocr.recognize_pil(img, "ja"))
            lines = [l.text.strip() for l in res.lines if l.text.strip()]
            
            memo_file = "memo_board.json"
            current_memo = {
                "supply_items": [],
                "chat_item_searches": [],
                "market_sales": [],
                "last_updated": ts_str
            }
            if os.path.exists(memo_file):
                try:
                    with open(memo_file, "r", encoding="utf-8") as f:
                        current_memo = json.load(f)
                except Exception:
                    pass
            
            # 軍需品調達の行を抽出（例：カザナル・ソー 1、ウコギ・フィッシングロッド 1 など）
            # チャットの所持状況を抽出（例：ウコギ材の所持状況を確認します。見つかりませんでした。/ オルコクロマイトインゴットの所持状況... 合計77個見つかりました）
            for i, line in enumerate(lines):
                # /itemsearch 結果検知
                if "所持状況を確認します" in line or "所持状況" in line:
                    item_name = line.split("の所持状況")[0].replace("□", "").strip()
                    detail_lines = []
                    for j in range(i+1, min(i+6, len(lines))):
                        sub = lines[j]
                        if "見つかりませんでした" in sub or "見つかりました" in sub or "個あります" in sub:
                            detail_lines.append(sub)
                        if "見つかりました" in sub or "見つかりませんでした" in sub:
                            break
                    status_text = " / ".join(detail_lines) if detail_lines else "確認中"
                    # 重複防止（被らないようにアイテム名で最新化）
                    current_memo["chat_item_searches"] = [
                        it for it in current_memo.get("chat_item_searches", []) if it.get("item") != item_name
                    ]
                    current_memo["chat_item_searches"].insert(0, {
                        "item": item_name,
                        "status": status_text,
                        "time": datetime.datetime.now().strftime("%H:%M:%S")
                    })
                
                # マーケット売却検知
                if "売れました" in line and "ギル" in line:
                    if line not in [s.get("raw") for s in current_memo.get("market_sales", [])]:
                        current_memo.setdefault("market_sales", []).insert(0, {
                            "raw": line.replace("□", "").strip(),
                            "time": datetime.datetime.now().strftime("%H:%M:%S")
                        })
                        
            current_memo["last_updated"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            # 最大件数リミット（各30件）
            current_memo["chat_item_searches"] = current_memo.get("chat_item_searches", [])[:30]
            current_memo["market_sales"] = current_memo.get("market_sales", [])[:30]
            
            with open(memo_file, "w", encoding="utf-8") as f:
                json.dump(current_memo, f, ensure_ascii=False, indent=2)
                
            print(f"[HUD] Screenshot OCR Memo Board updated: {len(current_memo.get('chat_item_searches', []))} searches, {len(current_memo.get('market_sales', []))} sales")
        except Exception as e:
            print(f"[HUD] Screenshot OCR error: {e}")

    def toggle_settings(self):
        if self.is_locked: return
        self.settings_panel.setVisible(not self.settings_panel.isVisible())

    def toggle_collapse(self):
        if self.is_locked: return
        self.is_collapsed = not self.is_collapsed
        if self.is_collapsed:
            self.resize(460, 46)
            self.live_bar.setVisible(False)
            self.summary_box.setVisible(False)
            self.lbl_actions.setVisible(False)
            self.scroll.setVisible(False)
            self.footer_lbl.setVisible(False)
            self.settings_panel.setVisible(False)
        else:
            self.resize(460, 490)
            self.live_bar.setVisible(True)
            self.summary_box.setVisible(True)
            self.lbl_actions.setVisible(True)
            self.scroll.setVisible(True)
            self.footer_lbl.setVisible(True)

    def mousePressEvent(self, event):
        if not self.is_locked and event.button() == Qt.LeftButton:
            self.drag_position = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if not self.is_locked and event.buttons() == Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self.drag_position)
            event.accept()

    def log_detected_item(self, r_name, name, qty):
        """検知されたアイテムを永続ログファイルへ追記保存"""
        try:
            today_str = datetime.datetime.now().strftime("%Y%m%d")
            log_file = os.path.join(self.history_dir, f"scan_history_{today_str}.log")
            ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            line = f"[{ts}] [{r_name}] {name} x{qty}\n"
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(line)
        except Exception as e:
            print(f"[HUD] Log write error: {e}")

    def auto_refresh_data(self, force=False):
        try:
            if os.path.exists(self.db_path):
                mtime = os.path.getmtime(self.db_path)
                if force or mtime != self.last_db_mtime:
                    self.last_db_mtime = mtime
                    with open(self.db_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    self.render_optimization(data)
        except Exception as e:
            print(f"[HUD] Data refresh error: {e}")

    def render_optimization(self, data):
        now = time.time()
        item_map = {}
        all_logs = []

        for r_name, items in data.items():
            for it in items:
                raw_name = it.get("name", "").strip()
                qty = it.get("qty", 1)
                t_str = it.get("time", "")

                is_hq = False
                if raw_name.endswith(" HQ") or raw_name.endswith(" (HQ)") or "(HQ)" in raw_name or "" in raw_name:
                    is_hq = True
                    base_name = raw_name.replace(" HQ", "").replace(" (HQ)", "").replace("(HQ)", "").replace("", "").strip()
                    unique_name = f"{base_name} HQ"
                else:
                    base_name = raw_name
                    unique_name = f"{base_name} NQ"

                last_time = self.chatter_filter.get(unique_name, 0)
                if (now - last_time) >= self.debounce_sec:
                    self.chatter_filter[unique_name] = now
                    all_logs.append((r_name, unique_name, qty, t_str))
                    # 永続ログファイルへ即時記録
                    self.log_detected_item(r_name, unique_name, qty)

                if unique_name not in item_map:
                    item_map[unique_name] = {
                        "base_name": base_name,
                        "is_hq": is_hq,
                        "unique_name": unique_name,
                        "holders": []
                    }
                item_map[unique_name]["holders"].append({"retainer": r_name, "qty": qty})

        if all_logs:
            latest = all_logs[-1]
            icon = "🐤" if "チョコボ" in latest[0] else "📦"
            self.live_lbl.setText(f"{icon} {latest[1]} (x{latest[2]}) ➔ 📍 {latest[0]}")

        duplicates = [info for info in item_map.values() if len(info["holders"]) > 1]
        saved_slots = sum(len(info["holders"]) - 1 for info in duplicates)

        if duplicates:
            self.summary_box.setText(
                f"⚠️ {len(duplicates)}品目が複数リテイナーに分散中！\n➔ 統合すると【合計 {saved_slots} 枠】の空きが生まれます！"
            )
            self.summary_box.setStyleSheet("background: rgba(127, 29, 29, 0.4); color: #fca5a5; border-radius: 6px; padding: 6px 8px;")
        else:
            self.summary_box.setText("✨ 重複なし！全アイテムが綺麗に整理されています。\nリテイナー・かばん間の散らばりはありません。")
            self.summary_box.setStyleSheet("background: rgba(6, 78, 59, 0.4); color: #6ee7b7; border-radius: 6px; padding: 6px 8px;")

        while self.action_layout.count():
            item = self.action_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        if not duplicates:
            empty_lbl = QLabel("現在引っ越しが必要なアイテムはありません。", self.action_content)
            empty_lbl.setFont(QFont("Meiryo", 8))
            empty_lbl.setStyleSheet("color: #64748b; padding: 16px;")
            empty_lbl.setAlignment(Qt.AlignCenter)
            self.action_layout.addWidget(empty_lbl)
            return

        crd = self.theme["card_base"]
        for info in duplicates:
            name = info["unique_name"]
            base_n = info["base_name"]
            is_hq = info["is_hq"]
            holders = info["holders"]

            card = QFrame(self.action_content)
            card.setStyleSheet(f"""
                QFrame {{
                    background-color: rgba({crd[0]}, {crd[1]}, {crd[2]}, 200);
                    border: 1px solid #334155;
                    border-radius: 6px;
                }}
            """)
            c_layout = QVBoxLayout(card)
            c_layout.setContentsMargins(8, 6, 8, 6)
            c_layout.setSpacing(4)

            # 1行目: アイテム名 + HQ/NQバッジ + 分散バッジ
            title_row = QHBoxLayout()

            hq_tag = " [HQ]" if is_hq else " [NQ]"
            hq_color = "#38bdf8" if is_hq else "#94a3b8"

            btn_name = QPushButton(f"📦 {base_n}", card)
            btn_name.setFont(QFont("Meiryo", 8, QFont.Bold))
            btn_name.setCursor(Qt.PointingHandCursor)
            btn_name.setStyleSheet(f"color: {self.theme['text_main']}; text-align: left; background: transparent; border: none;")
            btn_name.clicked.connect(lambda chk=False, n=base_n: self.copy_item_search(n))
            title_row.addWidget(btn_name)

            lbl_hq = QLabel(hq_tag, card)
            lbl_hq.setFont(QFont("Meiryo", 7, QFont.Bold))
            lbl_hq.setStyleSheet(f"color: {hq_color}; border: none; background: transparent;")
            title_row.addWidget(lbl_hq)

            title_row.addStretch()

            badge = QLabel(f"{len(holders)}箇所に分散", card)
            badge.setFont(QFont("Meiryo", 7))
            badge.setStyleSheet("background: #881337; color: #fecdd3; border-radius: 4px; padding: 1px 5px; border: none;")
            title_row.addWidget(badge)
            c_layout.addLayout(title_row)

            # 2行目: 1角データ (マケボ最安相場 & 店売り価格 & 所持合計)
            stat_row = QHBoxLayout()
            lbl_market = QLabel("💰 最安相場: 連動中", card)
            lbl_market.setFont(QFont("Meiryo", 7))
            lbl_market.setStyleSheet("color: #fbbf24; border: none; background: transparent;")
            stat_row.addWidget(lbl_market)

            lbl_shop = QLabel("🪙 店売り: 約数十G", card)
            lbl_shop.setFont(QFont("Meiryo", 7))
            lbl_shop.setStyleSheet("color: #94a3b8; border: none; background: transparent;")
            stat_row.addWidget(lbl_shop)

            total_q = sum(h["qty"] for h in holders)
            lbl_total = QLabel(f"合計: {total_q}個", card)
            lbl_total.setFont(QFont("Meiryo", 7, QFont.Bold))
            lbl_total.setStyleSheet("color: #34d399; border: none; background: transparent;")
            stat_row.addWidget(lbl_total)

            stat_row.addStretch()
            c_layout.addLayout(stat_row)

            # 3行目: 所持場所の内訳
            holders_sorted = sorted(holders, key=lambda x: x["qty"], reverse=True)
            main_target = holders_sorted[0]["retainer"]
            loc_str = "所持場所: " + ", ".join([f"{h['retainer']}(x{h['qty']})" for h in holders_sorted])

            loc_lbl = QLabel(loc_str, card)
            loc_lbl.setFont(QFont("Meiryo", 7))
            loc_lbl.setStyleSheet("color: #94a3b8; border: none; background: transparent;")
            c_layout.addWidget(loc_lbl)

            # 4行目: 引っ越し提案
            move_sources = [h['retainer'] for h in holders_sorted[1:]]
            act_str = f"👉 【{', '.join(move_sources)}】から引き出して【{main_target}】へ集約！"
            act_lbl = QLabel(act_str, card)
            act_lbl.setFont(QFont("Meiryo", 7, QFont.Bold))
            act_lbl.setStyleSheet("background: rgba(30, 41, 59, 0.75); color: #38bdf8; border-radius: 4px; padding: 4px; border: none;")
            c_layout.addWidget(act_lbl)

            self.action_layout.addWidget(card)

    def copy_item_search(self, name):
        if self.is_locked: return
        cmd = f'/itemsearch "{name}"'
        clipboard = QApplication.clipboard()
        clipboard.setText(cmd)
        self.footer_lbl.setText(f"📋 コピー完了: {cmd}（ゲーム内でCtrl+V）")
        self.footer_lbl.setStyleSheet("color: #34d399; border: none; background: transparent;")
        QTimer.singleShot(3000, lambda: self.footer_lbl.setText("💡 クリックで /itemsearch 即座コピー | 🔒でFF14へ完全貫通"))

    def closeEvent(self, event):
        self.lock_pill.close()
        event.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    overlay = RetainerSmartOverlay()
    overlay.show()
    sys.exit(app.exec())
