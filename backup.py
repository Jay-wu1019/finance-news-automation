#!/usr/bin/env python3
"""
GitHub 備援更新。主要更新由 Claude 每日排程負責，這裡只在需要時補上：
- 頁面兩小時內更新過就不重跑。
- 資料來源暫時有問題（錯誤碼 3）時等幾分鐘再試，最多三次；舊頁面還新就只留警告，不算失敗。
- 程式真的壞掉，或頁面已經太久沒更新，才回報失敗（GitHub 會寄信）。
"""

import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

TPE = timezone(timedelta(hours=8))
PAGE = "docs/index.html"
WAIT = int(os.environ.get("RETRY_WAIT", "300"))


def page_age(now=None):
    """頁面產生到現在幾小時；讀不到就當成很久"""
    try:
        with open(PAGE, encoding="utf-8") as f:
            m = re.search(r"頁面產生時間：(\d{4}/\d\d/\d\d \d\d:\d\d)", f.read())
        made = datetime.strptime(m[1], "%Y/%m/%d %H:%M").replace(tzinfo=TPE)
        return ((now or datetime.now(TPE)) - made).total_seconds() / 3600
    except Exception:
        return 9999.0


def limit(now=None):
    """超過幾小時沒更新才算真的出問題；週一和週日要扣掉週末"""
    return {0: 78, 5: 30, 6: 54}.get((now or datetime.now(TPE)).weekday(), 30)


def main():
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule" and page_age() < 2:
        print("::notice::兩小時內已更新過，這次備援不用跑")
        return 0
    code = 3
    for i in range(3):
        if i:
            time.sleep(WAIT)
        code = subprocess.run([sys.executable, "finance_news_scraper.py"]).returncode
        if code != 3:
            return code
    age = page_age()
    if age < limit():
        print(f"::warning::資料來源暫時有問題，保留 {age:.0f} 小時前的正確頁面，下次再更新")
        return 0
    print(f"::error::資料來源持續有問題，頁面已經 {age:.0f} 小時沒更新")
    return 1


if __name__ == "__main__":
    sys.exit(main())
