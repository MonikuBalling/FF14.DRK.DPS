// アイコンクリック時にサイドパネルを開く設定
chrome.sidePanel
  .setPanelBehavior({ openPanelOnActionClick: true })
  .catch((error) => console.error(error));

// タブの親子関係を記録するメモリマップ
const parentMap = {};

// タブが作成されたときに親タブ（openerTabId）があれば記録
chrome.tabs.onCreated.addListener((tab) => {
  if (tab.openerTabId) {
    parentMap[tab.id] = tab.openerTabId;
  }
});

// タブが閉じられたら記録をクリーンアップ
chrome.tabs.onRemoved.addListener((tabId) => {
  delete parentMap[tabId];
});

// サイドパネルからの問い合わせに応答
chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.type === "GET_PARENTS") {
    sendResponse({ parentMap });
  }
});
