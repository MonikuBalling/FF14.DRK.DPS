// background.js

chrome.sidePanel
  .setPanelBehavior({ openPanelOnActionClick: true })
  .catch((error) => console.error(error));

chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.action === "open_standalone_popup") {
    const targetUrl = request.targetUrl;

    // 開いているYouTubeページそのものを小型ポップアップウィンドウとして直接開く
    chrome.windows.create(
      {
        url: targetUrl,
        type: "popup",
        width: 440,
        height: 680,
        focused: true,
      },
      (newWindow) => {
        sendResponse({ status: "ok", windowId: newWindow.id });
      }
    );
    return true;
  }
});
