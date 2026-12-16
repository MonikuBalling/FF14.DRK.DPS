// popup_player.js
let videoId = "";
let isDraggingResize = false;
let startX = 0;
let startY = 0;
let startWidth = 380;
let startHeight = 620;
let startScreenX = 0;
let startScreenY = 0;
let currentWindowId = null;

document.addEventListener("DOMContentLoaded", async () => {
  const params = new URLSearchParams(window.location.search);
  videoId = params.get("v");
  const title = params.get("title");

  if (title) {
    const titleEl = document.getElementById("popup-title");
    if (titleEl) titleEl.textContent = decodeURIComponent(title);
    document.title = decodeURIComponent(title);
  }

  if (videoId) {
    const streamIframe = document.getElementById("stream-iframe");
    const chatIframe = document.getElementById("chat-iframe");

    if (streamIframe) {
      streamIframe.src = `https://www.youtube.com/embed/${videoId}?autoplay=1`;
    }
    if (chatIframe) {
      chatIframe.src = `https://www.youtube.com/live_chat?v=${videoId}&embed_domain=youtube.com`;
    }
  }

  // 現在のウィンドウIDを取得
  try {
    const win = await chrome.windows.getCurrent();
    currentWindowId = win.id;
  } catch (e) {}

  // レイアウト切替
  const btnBoth = document.getElementById("btn-both");
  const btnStream = document.getElementById("btn-stream");
  const btnChat = document.getElementById("btn-chat");

  if (btnBoth) btnBoth.addEventListener("click", () => setLayout("both"));
  if (btnStream) btnStream.addEventListener("click", () => setLayout("stream"));
  if (btnChat) btnChat.addEventListener("click", () => setLayout("chat"));

  // ↖️ 左上ドラッグでのウィンドウ拡大縮小リサイズ
  const resizeHandle = document.getElementById("nw-resize-handle");
  if (resizeHandle) {
    resizeHandle.addEventListener("mousedown", onResizeMouseDown);
  }
});

function onResizeMouseDown(e) {
  isDraggingResize = true;
  startX = e.screenX;
  startY = e.screenY;
  startWidth = window.outerWidth;
  startHeight = window.outerHeight;
  startScreenX = window.screenX;
  startScreenY = window.screenY;

  // ドラッグ中にiframe（動画やチャット）にマウスが吸い込まれないようにオーバーレイ表示
  const mask = document.getElementById("drag-mask");
  if (mask) mask.style.display = "block";

  document.addEventListener("mousemove", onResizeMouseMove);
  document.addEventListener("mouseup", onResizeMouseUp);
  e.preventDefault();
}

function onResizeMouseMove(e) {
  if (!isDraggingResize) return;

  // 左上を引っ張る: 左へ動かすと幅拡大、上へ動かすと高さ拡大
  const dx = e.screenX - startX;
  const dy = e.screenY - startY;

  const newWidth = Math.max(300, Math.min(1400, Math.round(startWidth - dx)));
  const newHeight = Math.max(400, Math.min(1200, Math.round(startHeight - dy)));
  const newLeft = Math.round(startScreenX + (startWidth - newWidth));
  const newTop = Math.round(startScreenY + (startHeight - newHeight));

  if (currentWindowId) {
    chrome.windows.update(currentWindowId, {
      width: newWidth,
      height: newHeight,
      left: newLeft,
      top: newTop,
    });
  }
}

function onResizeMouseUp() {
  if (!isDraggingResize) return;
  isDraggingResize = false;
  const mask = document.getElementById("drag-mask");
  if (mask) mask.style.display = "none";

  document.removeEventListener("mousemove", onResizeMouseMove);
  document.removeEventListener("mouseup", onResizeMouseUp);
}

function setLayout(mode) {
  const streamBox = document.getElementById("stream-box");
  const chatBox = document.getElementById("chat-box");
  const btnBoth = document.getElementById("btn-both");
  const btnStream = document.getElementById("btn-stream");
  const btnChat = document.getElementById("btn-chat");

  [btnBoth, btnStream, btnChat].forEach((b) => b && b.classList.remove("active"));

  if (mode === "both") {
    if (streamBox) {
      streamBox.style.display = "block";
      streamBox.style.flex = "0 0 50%";
    }
    if (chatBox) {
      chatBox.style.display = "block";
      chatBox.style.flex = "1";
    }
    if (btnBoth) btnBoth.classList.add("active");
  } else if (mode === "stream") {
    if (streamBox) {
      streamBox.style.display = "block";
      streamBox.style.flex = "1";
    }
    if (chatBox) chatBox.style.display = "none";
    if (btnStream) btnStream.classList.add("active");
  } else if (mode === "chat") {
    if (streamBox) streamBox.style.display = "none";
    if (chatBox) {
      chatBox.style.display = "block";
      chatBox.style.flex = "1";
    }
    if (btnChat) btnChat.classList.add("active");
  }
}
