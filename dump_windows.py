import win32gui

h = win32gui.GetTopWindow(None)
wins = []
while h:
    try:
        t = win32gui.GetWindowText(h)
        c = win32gui.GetClassName(h)
        if t or c:
            wins.append(f"{hex(h)} | Class: {c} | Title: {t}")
    except Exception:
        pass
    try:
        h = win32gui.GetWindow(h, 2)
    except Exception:
        break

with open("win_dump.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(wins))
print("Saved windows count:", len(wins))
