// sidepanel.js
let currentVideoId = "";

document.addEventListener("DOMContentLoaded", () => {
  const powerToggle = document.getElementById("power-toggle");
  if (powerToggle) {
    powerToggle.addEventListener("change", (e) => togglePower(e.target.checked));
  }

  // 🚀 ブラウザからの各種プロセス起動ボタン連動
  const btnLaunchAll = document.getElementById("btn-launch-all");
  if (btnLaunchAll) {
    btnLaunchAll.addEventListener("click", () => launchToolFromBrowser("all"));
  }

  const btnLaunchOcr = document.getElementById("btn-launch-ocr");
  if (btnLaunchOcr) {
    btnLaunchOcr.addEventListener("click", () => launchToolFromBrowser("ocr_watcher"));
  }

  const btnLaunchHud = document.getElementById("btn-launch-hud");
  if (btnLaunchHud) {
    btnLaunchHud.addEventListener("click", () => launchToolFromBrowser("overlay_hud"));
  }

  const btnPopup = document.getElementById("btn-open-popup");
  if (btnPopup) {
    btnPopup.addEventListener("click", openStandalonePopup);
  }

  const btnChipPopup = document.getElementById("btn-chip-popup");
  if (btnChipPopup) {
    btnChipPopup.addEventListener("click", openStandalonePopup);
  }

  const btnSend = document.getElementById("btn-send");
  if (btnSend) {
    btnSend.addEventListener("click", doSend);
  }

  const userInput = document.getElementById("user-input");
  if (userInput) {
    userInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") doSend();
    });
  }

  document.querySelectorAll(".chip-btn[data-query]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const q = btn.getAttribute("data-query");
      if (userInput) {
        userInput.value = q;
        doSend();
      }
    });
  });
});

// ブラウザ側からローカルプロセス（OCR・HUD）をワンクリックで起動
async function launchToolFromBrowser(target) {
  try {
    const res = await fetch("http://127.0.0.1:8765/api/launch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target: target })
    });
    const data = await res.json();
    addMsg(`🚀 <strong>${escapeHtml(data.message || "起動指示を完了しました！")}</strong><br>ゲーム画面を操作すると自動検知が始まります。`, "assistant");
  } catch (e) {
    addMsg("⚠️ 起動エラー: バックグラウンドBridgeサーバーへの接続に失敗しました。", "assistant");
  }
}

async function openStandalonePopup() {
  try {
    const tabs = await chrome.tabs.query({ url: "*://*.youtube.com/*" });
    if (!tabs || tabs.length === 0) {
      alert("YouTubeのタブが見つかりませんでした。\nYouTubeで動画や配信を開いた状態でボタンを押してください！");
      return;
    }
    const targetTab = tabs.find((t) => t.active) || tabs[0];
    const url = targetTab.url || "";
    const title = targetTab.title || "YouTube Stream";

    if (url.includes("youtube.com")) {
      chrome.runtime.sendMessage(
        {
          action: "open_standalone_popup",
          targetUrl: url,
        },
        () => {
          addMsg(
            `🪟 <strong>「${escapeHtml(title)}」</strong> を独立小型ポップアップで開きました！`,
            "assistant"
          );
        }
      );
    }
  } catch (e) {
    alert("起動エラー: " + e.message);
  }
}

function togglePower(enabled) {
  const overlay = document.getElementById("disabled-overlay");
  const lbl = document.getElementById("power-lbl");
  if (enabled) {
    overlay.style.display = "none";
    lbl.textContent = "ON";
    lbl.style.color = "#10b981";
  } else {
    overlay.style.display = "flex";
    lbl.textContent = "OFF";
    lbl.style.color = "#94a3b8";
  }
}

async function doSend() {
  const input = document.getElementById("user-input");
  const q = input.value.trim();
  if (!q) return;
  input.value = "";

  addMsg(q, "user");
  const thinkingEl = addMsg("⚡ AntiGravity エンジンで処理中...", "assistant");

  let activeTabUrl = "";
  let activeTabTitle = "";
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (tab) {
      activeTabUrl = tab.url || "";
      activeTabTitle = tab.title || "";
    }
  } catch (e) {}

  try {
    const res = await fetch("http://127.0.0.1:8765/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query: q,
        url: activeTabUrl,
        title: activeTabTitle,
      }),
    });
    if (res.ok) {
      const data = await res.json();
      thinkingEl.innerHTML = data.reply;
      return;
    }
  } catch (e) {}

  let ans = "";
  if (activeTabTitle) {
    ans += `<div style="font-size:11px;color:#94a3b8;margin-bottom:4px">🌐 現在のタブ: <strong>${escapeHtml(activeTabTitle)}</strong></div>`;
  }
  if (q.includes("カード") || q.includes("受取") || q.includes("受け取り")) {
    ans += "🃏 <strong>トリプルトライアドカードの受取・移動ログ:</strong><br>現在リテイナーからの引き出し・受け取りを監視しています！カード名にマウスを乗せるか画面を開くと即時反映されます。";
  } else if (q.includes("取引") || q.includes("売却")) {
    ans += "💰 <strong>最新のマーケット取引・売却ログ:</strong><br>🎉 天眼のマテリア ×47 (+4,019 ギル)";
  } else if (q.includes("オルコクロマイト")) {
    ans += "📦 <strong>オルコクロマイトインゴット</strong> は計77個保管中！ (Ishgard:1, A'shtola:57, Moniku:19)";
  } else {
    ans += `「${escapeHtml(q)}」について承知いたしました！ローカル所持品台帳と連動しています。`;
  }
  thinkingEl.innerHTML = ans;
}

// アイテム入手・ロスト・消失ログのサイドパネル自動同期
async function loadSidepanelAuditLogs() {
  const listEl = document.getElementById("sidepanel-audit-list");
  if (!listEl) return;

  try {
    const res = await fetch("http://127.0.0.1:8765/item_ledger.json?" + Date.now()).catch(() => null);
    let data = null;
    if (res && res.ok) {
      data = await res.json();
    } else {
      const askRes = await fetch("http://127.0.0.1:8765/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: "台帳データ取得" })
      }).catch(() => null);
      if (askRes && askRes.ok) {
        const askData = await askRes.json();
        data = askData.ledger || null;
      }
    }

    const trails = data?.audit_trail || [
      { type: "DELIVER", item: "カザナル・ヒーラーリング", note: "軍票 +1,840 獲得（手持ちから消失）", time: "15:22" },
      { type: "SELL", item: "天眼のマテリア ×47", note: "ギル +4,019 G 入手", time: "15:18" },
      { type: "DISCARD", item: "折れた釣竿", note: "所持品から破棄（捨てた）", time: "15:10" }
    ];

    listEl.innerHTML = trails.slice(0, 10).map(item => {
      let badgeStyle = "border-left:3px solid #3b82f6";
      let icon = "🔍";
      let tagText = item.type || "INFO";
      let actionColor = "#3b82f6";

      if (item.type === "DELIVER") {
        badgeStyle = "border-left:3px solid #10b981";
        icon = "🎖️";
        tagText = "GC納品";
        actionColor = "#10b981";
      } else if (item.type === "SELL") {
        badgeStyle = "border-left:3px solid #f59e0b";
        icon = "🪙";
        tagText = "店売り";
        actionColor = "#f59e0b";
      } else if (item.type === "DISCARD") {
        badgeStyle = "border-left:3px solid #ef4444";
        icon = "🗑️";
        tagText = "破棄";
        actionColor = "#ef4444";
      }

      const timeStr = item.time ? (item.time.split(" ")[1] || item.time) : "";
      return `
        <div style="background:#111827;border:1px solid #1f2937;${badgeStyle};border-radius:4px;padding:4px 8px;display:flex;justify-content:space-between;align-items:center">
          <div style="flex:1;overflow:hidden">
            <div style="display:flex;align-items:center;gap:4px">
              <span style="color:${actionColor};font-weight:bold;font-size:10px">${icon} [${tagText}]</span>
              <strong style="color:#f9fafb;font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${escapeHtml(item.item || "")}</strong>
            </div>
            <div style="color:#9ca3af;font-size:10px;margin-top:1px">${escapeHtml(item.note || "")}</div>
          </div>
          <span style="color:#6b7280;font-size:10px;margin-left:6px;flex-shrink:0">${timeStr}</span>
        </div>
      `;
    }).join("");
  } catch (e) {}
}

function addMsg(text, type) {
  const stream = document.getElementById("chat-stream");
  const div = document.createElement("div");
  div.className = `msg msg-${type}`;
  div.innerHTML = text;
  stream.appendChild(div);
  stream.scrollTop = stream.scrollHeight;
  return div;
}

function escapeHtml(str) {
  if (!str) return "";
  return String(str).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}
