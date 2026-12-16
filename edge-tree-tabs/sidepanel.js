const tabTreeContainer = document.getElementById("tab-tree");
const btnNewTab = document.getElementById("btn-new-tab");
const btnBatchMode = document.getElementById("btn-batch-mode");
const btnSettings = document.getElementById("btn-settings");
const settingsPanel = document.getElementById("settings-panel");
const btnCloseSettings = document.getElementById("btn-close-settings");

const batchBar = document.getElementById("batch-bar");
const batchCount = document.getElementById("batch-count");
const btnSelectAll = document.getElementById("btn-select-all");
const btnCloseSelected = document.getElementById("btn-close-selected");
const contextMenu = document.getElementById("context-menu");

// 設定項目エレメント
const settingDarkMode = document.getElementById("setting-dark-mode");
const settingAutoCollapse = document.getElementById("setting-auto-collapse");
const settingShowCount = document.getElementById("setting-show-count");
const settingFontSize = document.getElementById("setting-font-size");

let isBatchMode = false;
let selectedTabIds = new Set();
let contextTargetTabId = null;
let currentTabsList = [];

// 折りたたまれた親タブIDのSet
let collapsedTabIds = new Set();

// 設定のロード・保存
async function loadSettings() {
  const data = await chrome.storage.local.get(["darkMode", "autoCollapse", "showCount", "fontSize"]);
  if (data.darkMode !== undefined) settingDarkMode.checked = data.darkMode;
  if (data.autoCollapse !== undefined) settingAutoCollapse.checked = data.autoCollapse;
  if (data.showCount !== undefined) settingShowCount.checked = data.showCount;
  if (data.fontSize) settingFontSize.value = data.fontSize;
  applySettings();
}

function applySettings() {
  document.body.classList.toggle("force-dark", settingDarkMode.checked);
  document.body.style.fontSize = `${settingFontSize.value}px`;
}

[settingDarkMode, settingAutoCollapse, settingShowCount, settingFontSize].forEach(el => {
  el.addEventListener("change", () => {
    chrome.storage.local.set({
      darkMode: settingDarkMode.checked,
      autoCollapse: settingAutoCollapse.checked,
      showCount: settingShowCount.checked,
      fontSize: settingFontSize.value
    });
    applySettings();
    renderTabs();
  });
});

// 歯車ボタンで設定パネル開閉
btnSettings.addEventListener("click", () => {
  settingsPanel.classList.toggle("hidden");
});
btnCloseSettings.addEventListener("click", () => {
  settingsPanel.classList.add("hidden");
});

// 新しいタブ
btnNewTab.addEventListener("click", () => {
  chrome.tabs.create({});
});

// 一括モード
btnBatchMode.addEventListener("click", () => {
  isBatchMode = !isBatchMode;
  btnBatchMode.classList.toggle("active", isBatchMode);
  batchBar.classList.toggle("hidden", !isBatchMode);
  if (!isBatchMode) selectedTabIds.clear();
  renderTabs();
});

btnSelectAll.addEventListener("click", () => {
  if (selectedTabIds.size === currentTabsList.length) {
    selectedTabIds.clear();
  } else {
    currentTabsList.forEach(t => selectedTabIds.add(t.id));
  }
  updateBatchBar();
  renderTabs();
});

btnCloseSelected.addEventListener("click", async () => {
  if (selectedTabIds.size === 0) return;
  const ids = Array.from(selectedTabIds);
  selectedTabIds.clear();
  await chrome.tabs.remove(ids);
  updateBatchBar();
});

function updateBatchBar() {
  batchCount.textContent = `${selectedTabIds.size} 件選択中`;
  btnSelectAll.textContent = selectedTabIds.size === currentTabsList.length ? "選択解除" : "全選択";
}

// コンテキストメニュー
document.addEventListener("click", () => {
  contextMenu.classList.add("hidden");
});

document.getElementById("menu-close-this").addEventListener("click", () => {
  if (contextTargetTabId) chrome.tabs.remove(contextTargetTabId);
});

// このツリー（配下含む）を閉じる
document.getElementById("menu-close-tree").addEventListener("click", async () => {
  if (!contextTargetTabId) return;
  const idsToClose = [contextTargetTabId];

  const response = await chrome.runtime.sendMessage({ type: "GET_PARENTS" }).catch(() => ({ parentMap: {} }));
  const parentMap = (response && response.parentMap) || {};

  function collectChildren(parentId) {
    for (const [childIdStr, pId] of Object.entries(parentMap)) {
      if (pId === parentId) {
        const cId = parseInt(childIdStr, 10);
        idsToClose.push(cId);
        collectChildren(cId);
      }
    }
  }
  collectChildren(contextTargetTabId);
  await chrome.tabs.remove(idsToClose);
});

document.getElementById("menu-close-above").addEventListener("click", async () => {
  if (!contextTargetTabId) return;
  const targetIndex = currentTabsList.findIndex(t => t.id === contextTargetTabId);
  if (targetIndex > 0) {
    const ids = currentTabsList.slice(0, targetIndex).map(t => t.id);
    await chrome.tabs.remove(ids);
  }
});

document.getElementById("menu-close-below").addEventListener("click", async () => {
  if (!contextTargetTabId) return;
  const targetIndex = currentTabsList.findIndex(t => t.id === contextTargetTabId);
  if (targetIndex !== -1 && targetIndex < currentTabsList.length - 1) {
    const ids = currentTabsList.slice(targetIndex + 1).map(t => t.id);
    await chrome.tabs.remove(ids);
  }
});

document.getElementById("menu-close-others").addEventListener("click", async () => {
  if (!contextTargetTabId) return;
  const ids = currentTabsList.filter(t => t.id !== contextTargetTabId).map(t => t.id);
  if (ids.length > 0) await chrome.tabs.remove(ids);
});

// タブツリーの描画
async function renderTabs() {
  const currentWindow = await chrome.windows.getCurrent();
  const tabs = await chrome.tabs.query({ windowId: currentWindow.id });
  currentTabsList = tabs;

  const response = await chrome.runtime.sendMessage({ type: "GET_PARENTS" }).catch(() => ({ parentMap: {} }));
  const parentMap = (response && response.parentMap) || {};

  const tabMap = new Map();
  tabs.forEach(t => tabMap.set(t.id, t));

  // 各親の子リストを作成
  const childrenMap = new Map();
  for (const [childIdStr, parentId] of Object.entries(parentMap)) {
    const childId = parseInt(childIdStr, 10);
    if (tabMap.has(childId) && tabMap.has(parentId)) {
      if (!childrenMap.has(parentId)) childrenMap.set(parentId, []);
      childrenMap.get(parentId).push(childId);
    }
  }

  function getDepth(tabId, visited = new Set()) {
    if (visited.has(tabId)) return 0;
    visited.add(tabId);
    const parentId = parentMap[tabId];
    if (parentId && tabMap.has(parentId)) {
      return getDepth(parentId, visited) + 1;
    }
    return 0;
  }

  // 親が折りたたまれているかチェック
  function isHiddenByCollapsedParent(tabId) {
    let curr = parentMap[tabId];
    const visited = new Set();
    while (curr && tabMap.has(curr) && !visited.has(curr)) {
      if (collapsedTabIds.has(curr)) return true;
      visited.add(curr);
      curr = parentMap[curr];
    }
    return false;
  }

  // 子孫の総数をカウント
  function countDescendants(tabId) {
    let count = 0;
    const children = childrenMap.get(tabId) || [];
    count += children.length;
    children.forEach(c => {
      count += countDescendants(c);
    });
    return count;
  }

  tabTreeContainer.innerHTML = "";

  tabs.forEach(tab => {
    // 親が折りたたまれている場合は非表示
    if (isHiddenByCollapsedParent(tab.id)) {
      return;
    }

    const depth = Math.min(getDepth(tab.id), 5);
    const hasChildren = (childrenMap.get(tab.id) || []).length > 0;
    const isCollapsed = collapsedTabIds.has(tab.id);

    const item = document.createElement("div");
    item.className = "tab-item" + (tab.active ? " active" : "") + (selectedTabIds.has(tab.id) ? " checked" : "");
    item.style.paddingLeft = `${6 + depth * 14}px`;

    // 折りたたみトグルボタン (▼ / ▶)
    const toggle = document.createElement("div");
    toggle.className = "tab-toggle" + (hasChildren ? "" : " empty");
    toggle.textContent = isCollapsed ? "▶" : "▼";
    if (hasChildren) {
      toggle.title = isCollapsed ? "展開する" : "折りたたむ";
      toggle.addEventListener("click", (e) => {
        e.stopPropagation();
        if (collapsedTabIds.has(tab.id)) {
          collapsedTabIds.delete(tab.id);
        } else {
          collapsedTabIds.add(tab.id);
        }
        renderTabs();
      });
    }
    item.appendChild(toggle);

    // 一括モード時のチェックボックス
    if (isBatchMode) {
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.className = "tab-checkbox";
      checkbox.checked = selectedTabIds.has(tab.id);
      checkbox.addEventListener("click", (e) => {
        e.stopPropagation();
        if (checkbox.checked) {
          selectedTabIds.add(tab.id);
        } else {
          selectedTabIds.delete(tab.id);
        }
        item.classList.toggle("checked", checkbox.checked);
        updateBatchBar();
      });
      item.appendChild(checkbox);
    }

    // ファビコン
    const favicon = document.createElement("img");
    favicon.className = "tab-favicon";
    favicon.src = tab.favIconUrl || "icons/icon16.png";
    favicon.onerror = () => {
      favicon.src = "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'><circle cx='8' cy='8' r='6' fill='%23aaa'/></svg>";
    };
    item.appendChild(favicon);

    // タイトル
    const title = document.createElement("span");
    title.className = "tab-title";
    title.textContent = tab.title || "新しいタブ";
    item.appendChild(title);

    // 折りたたみ時の子タブ件数バッジ (設定でONの場合)
    if (hasChildren && isCollapsed && settingShowCount.checked) {
      const descendantCount = countDescendants(tab.id);
      const badge = document.createElement("span");
      badge.className = "badge-count";
      badge.textContent = `+${descendantCount}`;
      badge.title = `子タブが ${descendantCount} 件折りたたまれています`;
      item.appendChild(badge);
    }

    // 閉じるボタン
    const closeBtn = document.createElement("div");
    closeBtn.className = "tab-close";
    closeBtn.innerHTML = "&times;";
    closeBtn.title = "タブを閉じる";
    closeBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      chrome.tabs.remove(tab.id);
    });
    item.appendChild(closeBtn);

    // クリック処理
    item.addEventListener("click", () => {
      if (isBatchMode) {
        if (selectedTabIds.has(tab.id)) {
          selectedTabIds.delete(tab.id);
        } else {
          selectedTabIds.add(tab.id);
        }
        updateBatchBar();
        renderTabs();
      } else {
        chrome.tabs.update(tab.id, { active: true });
      }
    });

    // 右クリックメニュー
    item.addEventListener("contextmenu", (e) => {
      e.preventDefault();
      contextTargetTabId = tab.id;

      let x = e.clientX;
      let y = e.clientY;
      if (y + 190 > window.innerHeight) {
        y = window.innerHeight - 200;
      }
      contextMenu.style.left = `${x}px`;
      contextMenu.style.top = `${y}px`;
      contextMenu.classList.remove("hidden");
    });

    tabTreeContainer.appendChild(item);
  });

  updateBatchBar();
}

// リアルタイム反映
chrome.tabs.onCreated.addListener(renderTabs);
chrome.tabs.onUpdated.addListener(renderTabs);
chrome.tabs.onRemoved.addListener((tabId) => {
  collapsedTabIds.delete(tabId);
  renderTabs();
});
chrome.tabs.onActivated.addListener(renderTabs);
chrome.tabs.onMoved.addListener(renderTabs);

loadSettings().then(renderTabs);
