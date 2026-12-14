# GitHub 推送教學（GitHub Desktop 桌面版 & VS Code 指令版）

這份教學教你如何安全地把本機修改好的程式碼推送（Push）到 GitHub，並觸發 Render 與 GitHub Pages 自動更新。提供 **GitHub Desktop 桌面版** 與 **VS Code 終端機指令** 兩種做法，擇一使用即可。

---

## 一、 推送前的重要安全檢查

在按下提交之前，請先確認左側 **Changes（變更清單）** 內**絕對沒有**以下機密檔案：
- `neon帳密/` 資料夾（已加入 `.gitignore` 排除，正常情況不會出現）
- `.env`（已加入 `.gitignore` 排除）
- `*.db` 資料庫檔（例如 `backend/kcg_database.db`）

> 💡 **如果你在 Changes 清單中看到 `.env` 或 `backend/kcg_database.db`**：
> 因為它們以前曾經被追蹤過，請先**取消勾選**它們，或在該檔案上按右鍵選擇 **Discard changes...**，再照下面步驟處理。

---

## 二、 方法 A：使用 GitHub Desktop（桌面版）推送

1. **開啟 GitHub Desktop**
   - 確認左上角 **Current Repository** 顯示的是 `Official_website`。
   - 確認上方 **Current Branch** 顯示的是 `main`。

2. **檢查要上傳的檔案（Changes）**
   - 左側欄會列出所有你修改或新增的檔案。
   - 確認裡面**沒有** `neon帳密/` 或任何含密碼的檔案。
   - 確認你要推送的檔案前面都有打勾（✅）。

3. **填寫 Commit 訊息並提交（Commit）**
   - 看向左下角的輸入框：
     - **Summary (required)**：輸入這次修改的簡短說明，例如：`Update backend security and frontend features`
     - **Description**（可留空）：需要的話可補充細節。
   - 點擊下方的藍色按鈕 **Commit to main**。

4. **推送到 GitHub（Push）**
   - Commit 完成後，上方工具列（或畫面中央）會出現藍色按鈕 **Push origin**。
   - 點擊 **Push origin**，等待進度條跑完即可！

---

## 三、 方法 B：使用 VS Code 終端機指令推送

1. **在 VS Code 開啟專案資料夾**（`D:\Official_website`），按下快捷鍵 `` Ctrl + ` ``（或上方選單 **Terminal → New Terminal**）打開終端機。

2. **檢查目前變更狀態**
   ```powershell
   git status
   ```
   - 確認清單中**沒有** `neon帳密/`。
   - **（僅第一次建議執行）** 若你想順便讓 GitHub 停止追蹤以前殘留的 `.env` 與 `backend/kcg_database.db`（不會刪除你電腦裡的本機檔案），可先執行一次：
     ```powershell
     git rm --cached .env backend/kcg_database.db
     ```

3. **加入要上傳的檔案並建立 Commit**
   ```powershell
   git add .
   git commit -m "Update backend security and fix Render psycopg dependency"
   ```

4. **推送到 GitHub**
   ```powershell
   git push origin main
   ```

5. **若遇到 `rejected`（遠端有較新提交）**
   - 先拉回遠端最新紀錄並接上你的修改，再重新 push：
     ```powershell
     git pull --rebase origin main
     git push origin main
     ```

---

## 四、 常見狀況排解（桌面版）

- **按鈕顯示 `Fetch origin` 或 `Pull origin` 而不是 `Push origin`**：
  - 表示 GitHub 遠端有比你電腦還新的紀錄。先點 **Pull origin** 把遠端紀錄拉下來（若出現衝突再處理），之後就會變回 **Push origin**。
- **怎麼知道有沒有 Push 成功？**
  - 按完 `Push origin` 後，上方按鈕變回 `Fetch origin` 且沒有數字提示，就代表已經成功上傳到 GitHub！
  - 你可以打開瀏覽器到你的 GitHub Repo 頁面重新整理，確認最新 Commit 時間已更新。

---

## 五、 Push 之後會發生什麼事？

1. **前端（GitHub Pages）**：約 1～3 分鐘內會自動更新網站畫面。
2. **後端（Render）**：Render 會偵測到 GitHub 有新 Commit 而自動重新 Build 與 Deploy。
   - 你可以到 Render 後台看 **Events / Logs**，等狀態變成綠色的 **Live** 就完成更新了。
   - 驗證網址：`https://kcg-api.onrender.com/api/health`（看到 `{"status":"ok","database":"connected"}` 代表資料庫連線正常）。
