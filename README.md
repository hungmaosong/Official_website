# Official_website
君王卡牌研究室官網

請先閱讀 [賣家登入、UptimeRobot、Render 與 Brevo 設定教學](網站上線與寄信設定.md)。
正式環境上線前請先設定寄件人及 API 金鑰，否則新會員無法完成註冊。

本機執行後端測試可在專案根目錄使用 `python -B -X utf8 -m unittest discover -s backend/tests -v`。
測試使用暫存 SQLite 並模擬寄信，不會連到正式站。
