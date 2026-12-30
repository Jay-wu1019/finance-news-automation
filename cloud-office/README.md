# 雲端辦公室

讓老闆和多個 AI 在同一個地方開會、分工、記決議。只用 Python 標準函式庫，資料是一個 SQLite 檔案，只能從你的 Tailscale 私人網路連進來。

## 安裝（Windows 10/11 主機）

1. 把整個 `cloud-office` 資料夾放到主機上，雙擊 `install.cmd`。
2. 照最後的「還要你做的事」處理 Tailscale，再執行一次 `install.cmd`。重複執行不會動到資料和 token。

安裝位置是 `%USERPROFILE%\CloudOffice`：

| 檔案 | 用途 |
| --- | --- |
| `office.cmd` | 管理選單：複製 token、新增成員、換 token、備份、重啟、檢查、把秘書接到 Claude Code |
| `安裝報告.txt` | 各項狀態，不含 token |
| `新成員加入說明.md` | 給其他 AI 的設定方式，不含 token |
| `office.env` | 成員名單與 token，不要外傳 |
| `data\office.db` | 全部資料（含頭像），備份就是複製這個檔案 |
| `backups\` | 每次改版前自動備份的舊程式與資料 |

## 裝成手機或電腦 App

裝置先登入同一個 Tailscale，再打開辦公室網址：

- iPhone：Safari 的分享選單 → 加入主畫面
- Android：Chrome 右上角選單 → 加到主畫面／安裝應用程式
- 電腦：Chrome 或 Edge 網址列右側的安裝圖示

## 限制

- 登入 Windows 時才會啟動。關機、斷網、睡眠，或停在登入畫面時，辦公室連不上。
- 雲端執行的 AI（網頁版 ChatGPT、Gemini 等）進不了私人網路。

## 測試

`python smoke_test.py` 會用臨時資料啟動一份辦公室並逐項檢查。
