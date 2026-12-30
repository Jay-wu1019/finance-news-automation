#!/usr/bin/env python3
"""
錢線白話文｜by wu_wealth_lab
每次執行抓取台股/美股/匯率商品/新聞，檢查數字後產生 docs/index.html。
原則：查不到或對不起來的數字顯示「暫無」，大盤數字有問題就不更新頁面。
"""

import html
import json
import logging
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import requests

import flow
import rates
import stocks

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
log = logging.getLogger(__name__)

OUTPUT_PATH = "docs/index.html"
SITE_URL = "https://jay-wu1019.github.io/finance-news-automation/"
PREVIEW = os.environ.get("PREVIEW") == "1"
TPE = timezone(timedelta(hours=8))
NY = ZoneInfo("America/New_York")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
}
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/"
TWSE = "https://openapi.twse.com.tw/v1/exchangeReport/"
TW_NEWS_RSS = "https://tw.stock.yahoo.com/rss?category=tw-market"
US_NEWS_API = "https://api.cnyes.com/media/api/v1/newslist/category/us_stock?limit=30"
NEWS_COUNT = 4

TW_STOCKS = [("2330.TW", "台積電"), ("2454.TW", "聯發科"), ("2317.TW", "鴻海"), ("2382.TW", "廣達"),
             ("2308.TW", "台達電"), ("3008.TW", "大立光"), ("2882.TW", "國泰金"), ("2891.TW", "中信金"),
             ("1301.TW", "台塑"), ("2603.TW", "長榮")]
US_INDICES = [("^DJI", "道瓊工業"), ("^GSPC", "標普 500"), ("^IXIC", "那斯達克"), ("^SOX", "費城半導體")]
US_STOCKS = [("AAPL", "蘋果"), ("MSFT", "微軟"), ("NVDA", "輝達"), ("TSLA", "特斯拉"), ("META", "Meta"),
             ("GOOGL", "Alphabet"), ("AMZN", "亞馬遜"), ("NFLX", "網飛"), ("INTC", "英特爾"), ("TSM", "台積電 ADR")]
MACRO = ["USDTWD=X", "AUDTWD=X", "GC=F", "CL=F", "^VIX"]
SECTORS = {"半導體類指數": "半導體", "電子零組件類指數": "電子零組件", "電腦及週邊設備類指數": "電腦週邊",
           "金融保險類指數": "金融保險", "航運類指數": "航運", "塑膠類指數": "塑膠", "鋼鐵類指數": "鋼鐵",
           "生技醫療類指數": "生技醫療", "建材營造類指數": "建材營造", "觀光餐旅類指數": "觀光餐旅",
           "食品類指數": "食品", "油電燃氣類指數": "油電燃氣"}

# 八卦、社會案件，以及報明牌、喊目標價、券商推薦類的標題都不放上頁面
NEWS_BLOCK = re.compile(
    "婚外情|緋聞|外遇|性侵|性騷|情婦|醜聞|命案|自殺|輕生|殺害|裸照|"
    "目標價|喊價|(?<![\\d/月])\\d{1,2}台股|明牌|漲停|晨訊|晨報|投資建議|抄底|撿便宜|飆股|這[一1]?檔|這\\d+檔|\\d+檔|高股息(?:ETF|基金)|喊買|喊賣|下看|上看|血洗|殺紅眼|走私|遭竊|竊盜|逮捕|貼息|買進時機|進場時機|巴逆逆|反指標|吃肉|點名.{0,4}族群|法人點名|買進理由|幾檔|報酬率飆|[兩二三四五六七八九十]檔|挑戰[\\d,.萬千]+點|哪[一幾]?家公司|他重押|越攤越平|\\d+大首選|該換股|大屠殺|布局.{0,25}標的|還會再漲|[\\d,.萬]+點目標|滿倉|"
    "喊[^，,！!？?\\s]{0,10}?[\\d,.萬千]+[元點]|喊行情|受惠股|看好.{0,3}這[一1]?類股|點名.{0,6}[「」『』]|[\\d,.萬千]+點就是|就是底部|等不到[\\d,.萬千]+點|"
    "布局良機|預[計估期]重返|概念股.{0,4}(?:起飛|噴發|爆發|大漲)|親兒子|\\d字頭|配息率[\\d.]+%|績效稱冠|點評\\s?\\d{4,6}|\\d{1,2}強(?!颱|震)|列.{0,10}首選|\\d{4}年首選|年度首選|首選股|"
    "(?:有望|可望)(?:突破|站上|挑戰)[\\d,.萬千]+點|[\\d,.]+萬點.{0,20}(?:有望|可望)(?:突破|站上|挑戰)|"
    "名單一次看|別急著[買賣砍追]|[今明後]年也?不買|(?:竟|恐)?只剩[\\d,.萬千]+點|逢低.{0,4}布局|可換[\\d,.]+張|口袋名單|狂[買賣掃].{0,4}這|"
    "喊.{0,8}?[「『]?可以[買進]|逃命還是進場|績效飆|"
    "身價.{0,4}[百千\\d]+億|私下.{0,4}(?:近況|生活)|近況曝|"
    "00\\d{2,4}[A-Z]?[^，,！!？?\\s]{0,6}加碼|"
    "看好[^，,！!？?\\s、]{1,8}、[^，,！!？?\\s、]{1,8}|[\\d一二三四五六七八九十]類[^，,！!？?\\s]{0,6}利多|(?:下一波|最大)贏家|收[紅黑]機率|搶反彈|"
    "週[一二三四五六日]?[買賣].{0,3}週[一二三四五六日][買賣]|[「『]這[^」』]{1,12}(?:大廠|廠|股|公司|龍頭)[」』]|"
    "[落觸]底時間|(?:還能|能否|能不能)[衝攻站破][^，,！!？?\\s]{0,3}[\\d,.]+萬?點|分批(?:布局|佈局|進場|買進)|"
    "還能再[衝漲攻]|、[^，,！!？?\\s、]{1,8}有信心|上漲機率|最(?:樂觀|慘)[^，,！!？?\\s]{0,4}[\\d,.]+萬?點?|看好突破[\\d,.]+萬?點|買台股賺最多|把握加碼|[\\d,.]+萬點行情|行情蓄勢待發|"
    "(?:先|將|可望|有望|明年|年底前?|上半年|下半年)[衝攻][^，,！!？?\\s]{0,2}[\\d,.]+萬[\\d一二三四五六七八九千]?|"
    "遭錯殺|預言[^！!？?\\s]{0,10}(?:爆發|噴發|大漲)|績效奪冠|買它還|點名.{0,4}類股|點名下一波")
# 同一個主角一次只留一則，避免整排都是同一家公司
NEWS_TOPICS = ["台積電", "黃仁勳|輝達", "川普", "鴻海", "聯發科", "Google", "特斯拉|馬斯克", "比特幣"]


# ---------- 取數 ----------

def get_json(url, **params):
    r = requests.get(url, headers=HEADERS, params=params or None, timeout=20)
    r.raise_for_status()
    return r.json()


def get_json_retry(url, waits=(4, 10, 20)):
    """證交所 openapi 常斷線（connection reset），多試幾次再放棄"""
    for w in waits:
        try:
            return get_json(url)
        except Exception as e:
            log.warning("%s 失敗，%d 秒後重試：%s", url.rsplit("/", 1)[-1], w, e)
            time.sleep(w)
    return get_json(url)


def intraday_prev(symbol, day, tz):
    """5 分線裡 day 之前最近一個交易日的 (日期, 最後一筆)，用來佐證前一日收盤"""
    res = get_json(YAHOO + symbol, interval="5m", range="5d")["chart"]["result"][0]
    last = None
    for t, c in zip(res["timestamp"], res["indicators"]["quote"][0]["close"]):
        d = datetime.fromtimestamp(t, tz).date()
        if c is not None and d < day:
            last = (d, c)
    return last


def stale_prev_fix(symbol, prev, bars, day, tz):
    """
    Yahoo 的 chartPreviousClose 有時整天停在更早一天的收盤。只有三項都成立才改用日線的前一日收盤，
    否則原值不動，交給後面的核對擋下：
    prev 正好等於日線更早一天的收盤；日線最後一根是報價當天；5 分線的前一交易日與日線同一天、收盤也相符。
    """
    if len(bars) < 3 or not bars[-2][1] or not bars[-3][1]:
        return prev
    known, older = bars[-2][1], bars[-3][1]
    if abs(prev / older - 1) > 0.0001 or abs(prev - older) >= abs(prev - known):
        return prev
    dates = [datetime.fromtimestamp(t, tz).date() for t, _ in bars[-2:]]
    seen = intraday_prev(symbol, day, tz) if dates[1] == day else None
    if not seen or seen[0] != dates[0] or abs(seen[1] / known - 1) > 0.002 \
            or abs(seen[1] - known) >= abs(seen[1] - older):
        return prev
    log.info("%s 前一日收盤改用 %s 的 %s（Yahoo 停在更早一天的 %s）", symbol, dates[0], known, prev)
    return known


# Yahoo 的標普、道瓊日線偶爾整晚停在前一天（分鐘線已有新的一天）。這時改用分鐘線最後一筆當收盤，
# 並用追蹤同一指數的 ETF 當天漲跌幅佐證；那斯達克綜合、費半沒有夠貼近的 ETF，不補。
INDEX_PROXY = {"^GSPC": "SPY", "^DJI": "DIA"}
PROXY_TOLERANCE = 0.3  # 指數與 ETF 漲跌幅最多差幾個百分點


def stale_index_quote(symbol, name, day, bars):
    """
    日線沒落後就回傳 None，照原流程。落後時下列全部成立才採用分鐘線，否則丟出錯誤（頁面顯示暫無）：
    分鐘線最後一筆在美東 15:59 之後（已收盤）；指數日線最後一根是日線報價那天、收盤等於報價；
    ETF 報價是分鐘線那天、日線前一根正好是日線報價那天；指數與 ETF 漲跌幅相差不超過 PROXY_TOLERANCE。
    """
    etf = INDEX_PROXY.get(symbol)
    if not etf:
        return None
    quoted = datetime.fromtimestamp(day["regularMarketTime"], NY).date()
    res = get_json(YAHOO + symbol, interval="1m", range="1d")["chart"]["result"][0]
    pts = [(t, c) for t, c in zip(res.get("timestamp") or [], res["indicators"]["quote"][0]["close"]) if c is not None]
    if not pts:
        return None
    last_t = datetime.fromtimestamp(pts[-1][0], NY)
    price, today = pts[-1][1], last_t.date()
    if today <= quoted:
        return None
    if (last_t.hour, last_t.minute) < (15, 59):
        raise ValueError(f"日線停在 {quoted}，分鐘線 {today} 還沒收盤")
    valid = [(t, c) for t, c in bars if c is not None]
    if not valid or datetime.fromtimestamp(valid[-1][0], NY).date() != quoted \
            or abs(valid[-1][1] / day["regularMarketPrice"] - 1) > 0.0005:
        raise ValueError(f"日線停在 {quoted}，但日線最後一根對不上報價")
    prev = valid[-1][1]
    # ETF 現價取 range=1d 的報價（日線當天那根常缺收盤），前一日取日線，兩者日期都要對上
    ed = get_json(YAHOO + etf, interval="1d", range="1d")["chart"]["result"][0]["meta"]
    em = get_json(YAHOO + etf, interval="1d", range="1mo")["chart"]["result"][0]
    eb = [(datetime.fromtimestamp(t, NY).date(), c)
          for t, c in zip(em["timestamp"], em["indicators"]["quote"][0]["close"])
          if c is not None and datetime.fromtimestamp(t, NY).date() < today]
    if datetime.fromtimestamp(ed["regularMarketTime"], NY).date() != today or not eb or eb[-1][0] != quoted:
        raise ValueError(f"日線停在 {quoted}，{etf} 日期對不上，無法佐證")
    pct, etf_pct = (price / prev - 1) * 100, (ed["regularMarketPrice"] / eb[-1][1] - 1) * 100
    if abs(pct - etf_pct) > PROXY_TOLERANCE:
        raise ValueError(f"分鐘線漲跌 {pct:.2f}% 與 {etf} 的 {etf_pct:.2f}% 差太多")
    log.info("%s 日線停在 %s，改用 %s 分鐘線收盤 %.2f（%+.2f%%，%s %+.2f%%）",
             symbol, quoted, today, price, pct, etf, etf_pct)
    return {
        "symbol": symbol, "name": name, "price": price, "prev": prev,
        "change": price - prev, "pct": pct,
        "time": datetime(today.year, today.month, today.day, 16, 0, tzinfo=NY),
        "open": False,
        "history": [(datetime.fromtimestamp(t, NY), c) for t, c in valid] + [(last_t, price)],
    }


def holiday_prev_fix(symbol, price, prev, bars, day, tz):
    """
    期貨與 VIX 休市日（例如聖誕節）Yahoo 會把 range=1d 換到沒有交易的新一天，chartPreviousClose 直接等於現價，
    漲跌幅變成 0.00%。只有下列全部成立才改用日線前一根收盤：
    前一日收盤與現價完全相同；日線最後一根就是報價當天、收盤等於現價；前一根有收盤價。
    """
    if abs(prev - price) > 1e-9 or len(bars) < 2 or not bars[-1][1] or not bars[-2][1]:
        return prev
    last_day = datetime.fromtimestamp(bars[-1][0], tz).date()
    if last_day != day or abs(bars[-1][1] / price - 1) > 0.0005:
        return prev
    log.info("%s 前一日收盤等於現價（休市日），改用 %s 日線的 %s",
             symbol, datetime.fromtimestamp(bars[-2][0], tz).date(), bars[-2][1])
    return bars[-2][1]


EXDIV = {}


def cash_dividend(symbol, ts):
    """除息日參考價會先扣掉現金股利，核對時要一起算"""
    return EXDIV.get((symbol, datetime.fromtimestamp(ts, TPE).date().isoformat()), 0)


def fetch_quote(symbol, name="", official=None):
    """
    前一日收盤一律取 range=1d 的 chartPreviousClose。
    舊寫法拿「5 日序列倒數第二筆」，Yahoo 偶爾漏掉一天就會比到前兩天，漲跌幅整個錯掉。
    official 是證交所的 (日期, 前一日收盤, 當日收盤)，優先採用：Yahoo 的前一日收盤有時會停在更早幾天。
    報價比證交所新時，要日線的前一根正好是證交所那一天、收盤也相符（或 Yahoo 那天漏了收盤價），才拿證交所收盤當前一日收盤。
    """
    day = get_json(YAHOO + symbol, interval="1d", range="1d")["chart"]["result"][0]["meta"]
    month = get_json(YAHOO + symbol, interval="1d", range="1mo")["chart"]["result"][0]
    price, prev = day["regularMarketPrice"], day["chartPreviousClose"]
    if official and datetime.fromtimestamp(day["regularMarketTime"], TPE).date() == official[0]:
        prev = official[1]
    if not price or not prev:
        raise ValueError("缺少現價或前一日收盤")

    bars = list(zip(month["timestamp"], month["indicators"]["quote"][0]["close"]))
    tz = TPE if symbol.endswith(".TW") or symbol == "^TWII" else NY
    # 休市日 Yahoo 會在日線尾端多放一根沒有收盤價的新日期，先拿掉，否則「前一根」會變成報價當天自己
    while len(bars) > 1 and bars[-1][1] is None \
            and datetime.fromtimestamp(bars[-1][0], tz).date() > datetime.fromtimestamp(day["regularMarketTime"], tz).date():
        bars.pop()
    stale = stale_index_quote(symbol, name, day, bars)
    if stale:
        return stale
    if official and len(bars) > 1:
        day_before, today = (datetime.fromtimestamp(t, tz).date() for t, _ in bars[-2:])
        quoted = datetime.fromtimestamp(day["regularMarketTime"], tz).date()
        if today == quoted and day_before == official[0] and (bars[-2][1] is None or abs(bars[-2][1] / official[2] - 1) < 0.002):
            prev = official[2]
    traded = symbol.endswith(("=X", "=F"))  # 匯率/期貨的結算價與日線收盤定義不同，不互相比對
    if symbol.endswith("=F") or symbol.startswith("^") and symbol != "^TWII":  # VIX 等美股指數休市日也會這樣
        prev = holiday_prev_fix(symbol, price, prev, bars, datetime.fromtimestamp(day["regularMarketTime"], tz).date(), tz)
    if not traded:
        prev = stale_prev_fix(symbol, prev, bars, datetime.fromtimestamp(day["regularMarketTime"], tz).date(), tz)
    if not traded and len(bars) > 1:
        known = bars[-2][1]
        cash = cash_dividend(symbol, day["regularMarketTime"])
        if known and cash and abs((known - cash) / prev - 1) < 0.002:  # 除息日：昨收扣掉配息才是參考價
            known = None
        if known is None:
            bars[-2] = (bars[-2][0], prev)
        elif abs(known / prev - 1) > 0.002:
            raise ValueError(f"前一日收盤對不起來：{known} / {prev}")
        # 兩天收盤很接近時上面的容許值擋不住，再確認 prev 不是更早一天的收盤
        elif len(bars) > 2 and bars[-3][1] and abs(prev - bars[-3][1]) < abs(prev - known):
            raise ValueError(f"前一日收盤停在更早一天：{known} / {prev}")
    bars[-1] = (bars[-1][0], price)

    period = day.get("currentTradingPeriod", {}).get("regular", {})
    now = datetime.now(timezone.utc).timestamp()
    return {
        "symbol": symbol, "name": name, "price": price, "prev": prev,
        "change": price - prev, "pct": (price / prev - 1) * 100,
        "time": datetime.fromtimestamp(day["regularMarketTime"], tz),
        "open": period.get("start", 0) <= now < period.get("end", 0),
        "history": [(datetime.fromtimestamp(t, tz), c) for t, c in bars if c is not None],
    }


def fetch_many(items):
    """逐一抓報價；沒通過核對的等 20 秒再抓一次（Yahoo 常短暫回傳舊資料），仍不行才跳過。順序不變。"""
    items = [i if isinstance(i, tuple) else (i, "") for i in items]
    got, todo = {}, items
    for attempt in range(2):
        failed = []
        for symbol, name in todo:
            try:
                got[symbol] = fetch_quote(symbol, name)
            except Exception as e:
                failed.append((symbol, name))
                log.warning("%s %s：%s", "重抓" if attempt == 0 else "跳過", symbol, e)
        if not failed:
            break
        todo = failed
        if attempt == 0:
            time.sleep(20)
    return [got[s] for s, _ in items if s in got]

def fetch_macro():
    """
    日圓用「美元兌台幣 ÷ 美元兌日圓」換算：Yahoo 的 JPYTWD=X 即時報價比期交所與其他來源低約 1%。
    缺任何一邊就不給，頁面顯示暫無。
    """
    out = {q["symbol"]: q for q in fetch_many(MACRO)}
    usd, yen = out.get("USDTWD=X"), safe(lambda: fetch_quote("JPY=X"), None)
    if usd and yen:
        price, prev = usd["price"] / yen["price"], usd["prev"] / yen["prev"]
        out["JPYTWD=X"] = {**yen, "symbol": "JPYTWD=X", "price": price, "prev": prev,
                           "change": price - prev, "pct": (price / prev - 1) * 100, "history": []}
    return out


def same_session(*groups):
    """美股各檔要是同一個交易日；Yahoo 更新較慢、還停在前一天的項目不採用"""
    latest = max((q["time"].date() for g in groups for q in g), default=None)
    out = []
    for g in groups:
        for q in g:
            if q["time"].date() != latest:
                log.warning("跳過 %s：還停在 %s", q["symbol"], q["time"].date())
        out.append([q for q in g if q["time"].date() == latest])
    return out


def roc_date(text):
    return datetime(int(text[:-4]) + 1911, int(text[-4:-2]), int(text[-2:])).date()


def fetch_twse():
    """證交所公開資料：類股指數，以及用來核對 Yahoo 的官方收盤價"""
    rows = get_json_retry(TWSE + "MI_INDEX")
    day = roc_date(rows[0]["日期"])
    sectors, official, tw_prev = [], {}, None
    for r in rows:
        try:
            if r["指數"] == "發行量加權股價指數":
                close = official["^TWII"] = float(r["收盤指數"].replace(",", ""))
                points = abs(float(r["漲跌點數"].replace(",", "")))
                tw_prev = (day, round(close + (points if r["漲跌"] == "-" else -points), 2), close)
            elif r["指數"] in SECTORS:
                if r["漲跌百分比"] == "--":  # 變動不到 0.005% 時官方填「--」，用點數換算，不能整列漏掉
                    close, points = (float(r[k].replace(",", "")) for k in ("收盤指數", "漲跌點數"))
                    pct = round(points / close * 100, 2)
                    if pct > 0.01:
                        continue
                else:
                    pct = abs(float(r["漲跌百分比"]))
                sectors.append((SECTORS[r["指數"]], -pct if r["漲跌"] == "-" and pct else pct))
        except ValueError:
            continue
    stocks = get_json_retry(TWSE + "STOCK_DAY_ALL")
    if stocks and roc_date(stocks[0]["Date"]) == day:
        codes = {s for s, _ in TW_STOCKS}
        for r in stocks:
            if r["Code"] + ".TW" in codes and r["ClosingPrice"]:
                official[r["Code"] + ".TW"] = float(r["ClosingPrice"].replace(",", ""))
    return {"date": day, "sectors": sorted(sectors, key=lambda s: -s[1]), "official": official, "tw_prev": tw_prev}


def check_tw(quote, twse):
    """合理性檢查：單日漲跌停 10%，且要跟證交所官方收盤一致"""
    if abs(quote["pct"]) > 10.5:
        return False
    close = twse and twse["official"].get(quote["symbol"])
    if not close:
        return True
    traded = quote["time"].date()
    if traded == twse["date"] and not quote["open"]:
        target = quote["price"]
    elif traded > twse["date"] and (traded - twse["date"]).days <= 3:
        target = quote["prev"] + cash_dividend(quote["symbol"], quote["time"].timestamp())
    else:
        return True
    ok = abs(target / close - 1) < 0.002
    if not ok:
        log.warning("%s 與證交所不符：%s / %s", quote["symbol"], target, close)
    return ok


def grams(title):
    t = re.sub(r"[^\w]", "", re.sub(r"【.*?】|^快訊》?|^快訊／", "", title))
    return {t[i:i + 2] for i in range(len(t) - 1)}


def pick_news(items):
    """濾掉不適合的標題，同一件事只留一則"""
    picked = []
    for it in items:
        if NEWS_BLOCK.search(it["title"]) or len(it["title"]) < 12:
            continue
        g = grams(it["title"])
        topics = {t for t in NEWS_TOPICS if re.search(t, it["title"])}
        if any(topics & p["topics"] for p in picked):
            continue
        if any(len(g & p["g"]) / min(len(g), len(p["g"])) > 0.2 for p in picked):
            continue
        picked.append({**it, "g": g, "topics": topics})
        if len(picked) == NEWS_COUNT:
            break
    return picked


def fetch_tw_news():
    r = requests.get(TW_NEWS_RSS, headers=HEADERS, timeout=20)
    r.raise_for_status()
    out = []
    for i in ET.fromstring(r.content).findall("./channel/item"):
        title, link = (i.findtext("title") or "").strip(), (i.findtext("link") or "").strip()
        if title and link.startswith("https://"):
            out.append({"title": title, "link": link, "source": "Yahoo 股市",
                        "time": parsedate_to_datetime(i.findtext("pubDate")).astimezone(TPE)})
    return pick_news(out)


def fetch_us_news():
    out = []
    for i in get_json(US_NEWS_API)["items"]["data"]:
        if i.get("title") and i.get("newsId"):
            out.append({"title": html.unescape(i["title"]).strip(), "source": "鉅亨網",
                        "link": f"https://news.cnyes.com/news/id/{int(i['newsId'])}",
                        "time": datetime.fromtimestamp(i["publishAt"], TPE)})
    return pick_news(out)


def safe(fn, default):
    try:
        return fn()
    except Exception as e:
        log.warning("%s 失敗：%s", fn.__name__, e)
        return default


# ---------- 顯示 ----------

esc = html.escape


def cls(v):
    return "up" if v > 0 else "down" if v < 0 else "flat"


def pct(v):
    return f'{"▲" if v > 0 else "▼" if v < 0 else "—"} {abs(v):.2f}%'


def move(v):
    return f'{"漲" if v > 0 else "跌"} {abs(v):.2f}%' if round(v, 2) else "持平"


def stamp(q, short=False):
    d = f'{q["time"].month}/{q["time"].day}'
    return f'{d} 盤中 {q["time"]:%H:%M}' if q["open"] else f"{d} 收盤"


def chart(q):
    pts = [c for _, c in q["history"]]
    lo, hi = min(pts), max(pts)
    span = (hi - lo) or 1
    xy = [(i * 1000 / (len(pts) - 1), 10 + (hi - v) / span * 280) for i, v in enumerate(pts)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in xy)
    data = ";".join(f"{d.month}/{d.day},{v:.2f},{y / 3:.2f}" for (d, v), (_, y) in zip(q["history"], xy))
    ihi, ilo = pts.index(hi), pts.index(lo)

    def mark(i, v, where):
        x = i * 100 / (len(pts) - 1)
        side = "l" if x < 15 else "r" if x > 85 else "c"
        return f'<span class="mk {where} {side}" style="left:{x:.1f}%">{v:,.0f}</span>'

    first, last = q["history"][0][0], q["history"][-1][0]
    return f'''<figure class="chart" id="chart" data-p="{data}" tabindex="0" aria-label="加權指數近一個月走勢，最高 {hi:,.0f}，最低 {lo:,.0f}，目前 {pts[-1]:,.0f}">
{mark(ihi, hi, "hi")}<div class="plot"><svg viewBox="0 0 1000 300" preserveAspectRatio="none" aria-hidden="true">
<polygon points="0,300 {line} 1000,300"/><polyline points="{line}"/></svg>
<i class="dot" style="left:100%;top:{xy[-1][1] / 3:.2f}%"></i><i class="cur" hidden></i><output hidden></output></div>{mark(ilo, lo, "lo")}
<figcaption><span>{first.month}/{first.day}</span><span>近一個月走勢</span><span>{last.month}/{last.day}</span></figcaption></figure>'''


def highlights(tw, us_idx, us_stocks, macro):
    """三個重點：全部由數字套公式產生，不做預測、不下判斷"""
    out = []
    amount = abs(tw["pct"]) / 100 * 100000
    out.append((f'台股{"目前" if tw["open"] else ""}{move(tw["pct"])}',
                f'如果有 10 萬元完全跟著大盤走，{"到現在" if tw["open"] else "這一天"}帳面大約'
                f'{"多" if tw["pct"] > 0 else "少"} {amount:,.0f} 元。', cls(tw["pct"])))
    if us_idx:
        ups = sum(q["pct"] > 0 for q in us_idx)
        n = len(us_idx)
        full = n == len(US_INDICES)  # 有指數缺資料時不能說「全漲」「全跌」
        title = ("美股主要指數全漲" if full and ups == n else "美股主要指數全跌" if full and ups == 0
                 else f"美股主要指數 {ups} 漲 {n - ups} 跌")
        big = max(us_idx, key=lambda q: abs(q["pct"]))
        body = f'變動最大的是{big["name"]}，{move(big["pct"])}。'
        if us_stocks:
            s = max(us_stocks, key=lambda q: abs(q["pct"]))
            body += f'大型股裡{s["name"]}波動最大，{move(s["pct"])}。'
        out.append((title, body, cls(big["pct"])))
    usd = macro.get("USDTWD=X")
    if usd:
        diff = round(usd["change"] * 1000)
        out.append((f'換 1,000 美元要 {usd["price"] * 1000:,.0f} 元',
                    (f'比前一日{"多" if diff > 0 else "少"}付 {abs(diff):,} 元，' if diff else "和前一日差不多，")
                    + (f'台幣變{"貶" if diff > 0 else "升"}了一點。' if diff else "台幣持平。")
                    + "銀行實際牌告價會再加上買賣價差。", "flat"))
    return out


MACRO_ITEMS = [  # 網址代號, 報價代號, 名稱, 顯示格式, 說明
    ("usd", "USDTWD=X", "美元", lambda p: f"{p:.2f}", lambda p: "1 美元換多少台幣"),
    ("jpy", "JPYTWD=X", "日圓", lambda p: f"{p:.4f}", lambda p: f"換 1 萬日圓約 {p * 10000:,.0f} 元台幣"),
    ("aud", "AUDTWD=X", "澳幣", lambda p: f"{p:.2f}", lambda p: "1 澳幣換多少台幣"),
    ("gold", "GC=F", "黃金", lambda p: f"{p:,.0f}", lambda p: "期貨價，每盎司美元"),
    ("oil", "CL=F", "原油", lambda p: f"{p:.2f}", lambda p: "西德州期貨價，每桶美元"),
    ("vix", "^VIX", "VIX 恐慌指數", lambda p: f"{p:.1f}", lambda p: "數字越高，代表市場預期波動越大"),
]


def macro_rows(m, series):
    out = ""
    for key, sym, name, value, note in MACRO_ITEMS:
        q = m.get(sym)
        if not q:
            out += f'<li><div class="cell"><b>{name}</b><span class="v">暫無</span></div></li>'
            continue
        body = (f'<b>{name}</b><span class="v">{value(q["price"])}</span>'
                f'<span class="p {cls(q["pct"])}">{pct(q["pct"])}</span><small>{note(q["price"])}</small>')
        out += (f'<li><button type="button" class="cell" data-m="{key}" aria-haspopup="dialog">{body}<em>看走勢</em></button></li>'
                if sym in series else f'<li><div class="cell">{body}</div></li>')
    return out


def points(v):
    """殖利率的變動用百分點，不用漲跌百分比，免得被誤會成獲利"""
    v = round(v, 2)
    return "和前次相同" if not v else f'{"▲" if v > 0 else "▼"} {abs(v):.2f} 個百分點'


def md(n, monthly=False):
    y, m, d = n // 10000, n // 100 % 100, n % 100
    return f"{y}/{m} 月資料" if monthly else f"{m}/{d}"


def bond_block(bonds):
    if not bonds:
        return ""
    by = {b["k"]: b for b in bonds}
    out = ""
    if "us" in by:
        s = by["us"]["s"]
        ten = s["10 年"]
        now, step = ten["v"][-1], ten["v"][-1] - ten["v"][-2]
        rows = "".join(f'<li><b>{t}</b><span class="v">{x["v"][-1]:.2f}%</span>'
                       f'<span class="{cls(round(x["v"][-1] - x["v"][-2], 2))}">{points(x["v"][-1] - x["v"][-2])}</span></li>'
                       for t, x in s.items() if t != "10 年")
        out += f'''<button type="button" class="us10" data-m="us" aria-haspopup="dialog"><span class="lead"><b>美國 10 年期</b><small>{md(ten["d"][-1])} 收盤</small></span>
<span class="v">{now:.2f}%</span><span class="p {cls(round(step, 2))}">{points(step)}</span>
<span class="say">美國政府現在借錢 10 年，每年大約要付 {now:.2f}% 的利息。全球的房貸、公司借款和債券價格，常拿它當基準。</span><em>看走勢</em></button>
<ul class="tenors">{rows}</ul>'''
    rest = [b for b in bonds if b["k"] != "us"]
    if rest:
        top = max(b["s"]["10 年"]["v"][-1] for b in rest)
        rows = ""
        for b in sorted(rest, key=lambda b: (b["k"] != "tw", -b["s"]["10 年"]["v"][-1])):
            x = b["s"]["10 年"]
            rows += (f'<li><button type="button" data-m="{b["k"]}" aria-haspopup="dialog"><b>{b["n"]}<small>{md(x["d"][-1], b["m"])}</small></b>'
                     f'<span class="track"><i style="width:{max(x["v"][-1], 0) / top * 100:.1f}%"></i></span><span class="n">{x["v"][-1]:.2f}%</span></button></li>')
        out += f'<h3>其他國家的 10 年期公債</h3><ul class="nations">{rows}</ul>'
    return (f'<section class="band bonds" id="bonds"><h2>各國公債殖利率</h2><p class="note">可以想成各國政府借錢的年利率，點一下看走勢</p>{out}</section>')


def detail_data(macro, series, bonds):
    """給走勢視窗用的資料，直接內嵌在頁面裡"""
    items = []
    for key, sym, name, _, _ in MACRO_ITEMS:
        if sym in series:
            items.append({"k": key, "n": name, "g": round(macro[sym]["pct"], 2), "s": rates.pack(series[sym])})
    usd = macro.get("USDTWD=X")
    data = {"usd": usd and round(usd["price"], 4), "macro": items, "bonds": bonds}
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")

def stock_block(title, stocks, note, show_price):
    if not stocks:
        return f'<details><summary>{title}<span>暫無資料</span></summary></details>'
    s = sorted(stocks, key=lambda q: -q["pct"])
    top, low = s[0], s[-1]
    # 全部下跌時不能說「漲最多」，全部上漲時也不能說「跌最多」
    a = "漲最多" if top["pct"] > 0 else "相對抗跌"
    b = "跌最多" if low["pct"] < 0 else "漲幅最小"
    rows = "".join(
        f'<tr><th scope="row">{esc(q["name"])}<small>{esc(q["symbol"].replace(".TW", ""))}</small></th>'
        + (f'<td>{q["price"]:,.2f}</td>' if show_price else "")
        + f'<td class="{cls(q["pct"])}">{pct(q["pct"])}</td></tr>' for q in s)
    ups = sum(q["pct"] > 0 for q in s)
    downs = sum(q["pct"] < 0 for q in s)
    return f'''<div class="stocks"><h3>{title}</h3><p class="note">{note}，{ups} 檔漲、{downs} 檔跌</p>
<dl><div><dt>{a}</dt><dd>{esc(top["name"])} <span class="{cls(top["pct"])}">{pct(top["pct"])}</span></dd></div>
<div><dt>{b}</dt><dd>{esc(low["name"])} <span class="{cls(low["pct"])}">{pct(low["pct"])}</span></dd></div></dl>
<details><summary>看全部 {len(s)} 檔</summary><table><thead><tr><th>公司</th>{"<th>股價（美元）</th>" if show_price else ""}<th>漲跌幅</th></tr></thead><tbody>{rows}</tbody></table></details></div>'''


def news_block(title, items):
    if not items:
        return f"<div><h3>{title}</h3><p>目前沒有適合的新聞。</p></div>"
    li = "".join(f'<li><a href="{esc(n["link"])}" target="_blank" rel="noopener">{esc(n["title"])}</a>'
                 f'<small>{n["source"]}，{n["time"].month}/{n["time"].day} {n["time"]:%H:%M}</small></li>' for n in items)
    return f"<div><h3>{title}</h3><ul>{li}</ul></div>"


def sector_block(twse):
    if not twse or not twse["sectors"]:
        return ""
    s = twse["sectors"]
    top = max(abs(p) for _, p in s) or 1
    has_up, has_down = any(p > 0 for _, p in s), any(p < 0 for _, p in s)
    mode = "both" if has_up and has_down else "one"
    rows = "".join(
        f'<li><b>{n}</b><span class="track {mode}"><i class="{cls(p)}" style="width:{abs(p) / top * (50 if mode == "both" else 100):.1f}%"></i></span>'
        f'<span class="p {cls(p)}">{pct(p)}</span></li>' for n, p in s)
    best, worst = s[0], s[-1]
    head = (f"{best[0]}最強，{worst[0]}最弱" if has_up else f"產業全面下跌，{worst[0]}跌最多，{best[0]}最抗跌")
    d = twse["date"]
    return f'''<section class="band sectors"><h2>{head}</h2><p class="note">證交所類股指數，{d.month}/{d.day} 收盤</p><ul>{rows}</ul></section>'''


def search_block(n):
    if not n:
        return "", ""
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "search.js"), encoding="utf-8") as f:
        js = f.read()
    return f'''<section class="band find" id="find"><h2>查一檔股票</h2>
<p class="note">台股、美股和 ETF 共約 {n // 100 * 100:,} 檔，輸入代號或名稱</p>
<div class="box"><label for="q" class="sr">股票代號或名稱</label>
<input id="q" type="search" placeholder="例如 2330、台積電、NVDA、蘋果" autocomplete="off" autocapitalize="off" spellcheck="false" role="combobox" aria-expanded="false" aria-controls="hits" aria-autocomplete="list">
<ul id="hits" role="listbox" hidden></ul></div>
<p class="quick" id="quick"></p><div id="card" aria-live="polite"></div></section>''', f"<script>{js}</script>"


SHEET = '''<dialog id="sheet" aria-labelledby="st"><div class="in"><header><h2 id="st"></h2><button type="button" id="sx" aria-label="關閉">關閉</button></header>
<div id="sb"></div></div></dialog>'''


def render(tw, tw_stocks, us_idx, us_stocks, macro, twse, tw_news, us_news, n_stocks=0, series=None, bonds=None, money=None):
    series, bonds = series or {}, bonds or []
    now = datetime.now(TPE)
    hi = "".join(f'<li class="{c}"><h3>{t}</h3><p>{b}</p></li>' for t, b, c in highlights(tw, us_idx, us_stocks, macro))
    idx = "".join(f'<li><b>{q["name"]}</b><span class="v">{q["price"]:,.0f}</span><span class="p {cls(q["pct"])}">{pct(q["pct"])}</span></li>' for q in us_idx)
    if us_idx:
        have = {q["symbol"] for q in us_idx}
        idx += "".join(f'<li><b>{n}</b><span class="v">暫無</span></li>' for s, n in US_INDICES if s not in have)
    us_stamp = f"美東時間 {stamp(us_idx[0])}" if us_idx else "暫無資料"
    desc = "每日市場，用聽得懂的話拆解給你看。台股、美股、匯率與財經新聞重點整理。"
    preview = ('<meta name="claude:search" content="台股與美股每日行情頁：加權指數走勢、三個白話重點、財經新聞、類股冷熱、匯率與商品。深藍配金色的一頁式財經網站。">'
               if PREVIEW else "")
    find, find_js = search_block(n_stocks)
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sheet.js"), encoding="utf-8") as f:
        sheet_js = f.read()
    flag = '<p class="flag">改版預覽，尚未上線。數字為產生當下的真實資料，不會自動更新。</p>' if PREVIEW else ""
    css = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "style.css"), encoding="utf-8").read()
    return f'''<!DOCTYPE html>
<html lang="zh-Hant-TW"><head><meta charset="UTF-8">
<title>錢線白話文</title>{preview}
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="description" content="{desc}">
<meta name="theme-color" content="#0B1F3A">
<meta property="og:type" content="website"><meta property="og:site_name" content="錢線白話文">
<meta property="og:title" content="錢線白話文｜by wu_wealth_lab"><meta property="og:description" content="{desc}">
<meta property="og:url" content="{SITE_URL}"><meta property="og:image" content="{SITE_URL}og.png">
<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='7' fill='%230B1F3A'/%3E%3Cpath d='M6 21l7-8 5 5 8-9' fill='none' stroke='%23C9A84C' stroke-width='3.5' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Huninn&family=Noto+Sans+TC:wght@400;700&display=swap">
<style>{css}</style></head><body>
<header class="band">{flag}
<h1>錢線白話文</h1><p class="tag">每日市場，用聽得懂的話拆解給你看</p>
<p class="by">by <a href="https://instagram.com/wu_wealth_lab" target="_blank" rel="noopener">wu_wealth_lab</a></p>
<div class="hero"><div class="now"><p>台股加權指數<small>{stamp(tw)}</small></p>
<strong>{tw["price"]:,.0f}</strong><p class="{cls(tw["pct"])}">{pct(tw["pct"])}<span>{tw["change"]:+,.0f} 點</span></p></div>
{chart(tw)}</div></header>
<main>
{find}
<section class="band three"><h2>今天先看這三件事</h2><ol>{hi}</ol></section>
<section class="band news"><h2>值得點開的新聞</h2><div class="two">{news_block("台股", tw_news)}{news_block("美股", us_news)}</div></section>
{flow.block(money)}
{sector_block(twse)}
<section class="band us"><h2>美股四大指數</h2><p class="note">{us_stamp}</p><ul class="cells">{idx or "<li>暫無資料</li>"}</ul></section>
<section class="band"><h2>大家熟悉的公司</h2><div class="two">{stock_block("台股", tw_stocks, stamp(tw), False)}{stock_block("美股", us_stocks, us_stamp, True)}</div></section>
{bond_block(bonds)}
<section class="band macro" id="macro"><h2>匯率與商品</h2><p class="note">漲跌幅為與前一日相比，點一下看走勢和換算</p><ul class="cells">{macro_rows(macro, series)}</ul></section>
</main>
<footer class="band"><p class="fname">錢線白話文</p>
<p>想看保險和理財觀念怎麼拆解，到 Instagram 找 <a href="https://instagram.com/wu_wealth_lab" target="_blank" rel="noopener">@wu_wealth_lab</a>。</p>
<p class="fine">頁面產生時間：{now:%Y/%m/%d %H:%M}（台灣時間）。平日自動更新，實際時間可能延後，請以各區塊標示為準。紅色代表上漲，綠色代表下跌。<br>
資料來源：臺灣證券交易所、各國財政部與央行、證券櫃檯買賣中心、Nasdaq、Yahoo Finance；新聞來源：Yahoo 股市、鉅亨網。<br>
本站僅整理公開市場資訊，不構成投資建議，也不推薦任何個股或商品。</p></footer>
<script>{{
const c=document.getElementById('chart'),pl=c.querySelector('.plot'),cu=c.querySelector('.cur'),o=c.querySelector('output');
const p=c.dataset.p.split(';').map(s=>s.split(','));let k=p.length-1;
const show=i=>{{k=Math.max(0,Math.min(p.length-1,i));const x=k/(p.length-1)*100;cu.hidden=o.hidden=false;cu.style.left=x+'%';cu.style.setProperty('--y',p[k][2]+'%');
o.textContent=p[k][0]+'　'+Number(p[k][1]).toLocaleString('en-US',{{maximumFractionDigits:0}});o.style.left=Math.max(12,Math.min(88,x))+'%'}};
const hide=()=>{{cu.hidden=o.hidden=true}};
pl.addEventListener('pointermove',e=>{{const r=pl.getBoundingClientRect();show(Math.round((e.clientX-r.left)/r.width*(p.length-1)))}});
pl.addEventListener('pointerdown',e=>{{const r=pl.getBoundingClientRect();show(Math.round((e.clientX-r.left)/r.width*(p.length-1)))}});
pl.addEventListener('pointerleave',hide);c.addEventListener('blur',hide);
c.addEventListener('keydown',e=>{{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){{e.preventDefault();show(k+(e.key==='ArrowLeft'?-1:1))}}}});
}}</script>{find_js}
{SHEET}
<script type="application/json" id="mdata">{detail_data(macro, series, bonds)}</script><script>{sheet_js}</script></body></html>
'''


def main():
    EXDIV.update(safe(stocks.load_exdiv, {}))
    twse = safe(fetch_twse, None)
    quote = safe(lambda: fetch_quote("^TWII", "加權指數", twse and twse["tw_prev"]), None)
    tw = [quote] if quote else []
    if not tw or not check_tw(tw[0], twse):
        log.error("大盤數字缺漏或與證交所不符，保留現有頁面")
        sys.exit(3)  # 3 = 資料來源有問題、舊頁面沒動；其他錯誤碼才是程式壞掉
    tw_stocks = [q for q in fetch_many(TW_STOCKS) if check_tw(q, twse)]
    us_idx, us_stocks = same_session(fetch_many(US_INDICES), fetch_many(US_STOCKS))
    lookup = safe(stocks.build, None)
    if not lookup:  # 這次沒更新成功就沿用舊檔，卡片上會標示資料時間
        lookup = {"total": safe(stocks.count_rows, 0)}
    macro = fetch_macro()
    page = render(tw[0], tw_stocks, us_idx, us_stocks,
                  macro, twse,
                  safe(fetch_tw_news, []), safe(fetch_us_news, []), lookup["total"],
                  safe(lambda: rates.macro_series(macro), {}), safe(lambda: rates.load_bonds(OUTPUT_PATH), []),
                  safe(flow.load, {}))
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        f.write(page)
    log.info("已更新 %s", OUTPUT_PATH)


if __name__ == "__main__":
    main()
