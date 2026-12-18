"""
匯率商品走勢與各國公債殖利率。
公債一律用各國官方資料：美國財政部、日本財務省、德國央行、英國央行、加拿大央行、澳洲央行、臺灣中央銀行。
某一國抓不到時，沿用上一版頁面裡的資料（畫面上會標示日期）；數字不合理就不顯示。
"""

import csv
import io
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

log = logging.getLogger(__name__)
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"}
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/"
TPE = timezone(timedelta(hours=8))
ORDER = ["us", "tw", "jp", "de", "uk", "ca", "au"]


def text(url, **params):
    r = requests.get(url, headers=HEADERS, params=params or None, timeout=45)
    r.raise_for_status()
    return r.content.decode("utf-8-sig", "replace")


def today():
    return datetime.now(TPE).date()


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# ---------- 匯率與商品的一年走勢 ----------

def trade_day(symbol, when):
    """
    報價屬於哪個交易日。匯率日線以倫敦日期為準；期貨在紐約 18:00 換日，之後算隔天。
    直接用紐約日期的話，台灣上午的現價會蓋掉前一日收盤，日期也少一天。
    """
    if symbol.endswith("=X"):
        return when.astimezone(ZoneInfo("Europe/London")).date()
    if symbol.endswith("=F"):
        return (when.astimezone(ZoneInfo("America/New_York")).replace(tzinfo=None) + timedelta(hours=6)).date()
    return when.date()


def closes(symbol):
    r = json.loads(text(YAHOO + symbol, interval="1d", range="1y"))["chart"]["result"][0]
    tz = timezone(timedelta(seconds=r["meta"].get("gmtoffset", 0)))
    out = {}
    for t, v in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]):
        d = trade_day(symbol, datetime.fromtimestamp(t, tz))
        if v and d.weekday() < 5:
            out[d] = v
    return out


def macro_series(quotes):
    """{代號: [(日期, 收盤)]}；日圓同樣用美元台幣 ÷ 美元日圓換算，最後一點換成頁面上的現價"""
    need = ["USDTWD=X", "JPY=X", "AUDTWD=X", "GC=F", "CL=F", "^VIX"]
    raw = {}
    for s in need:
        try:
            raw[s] = closes(s)
        except Exception as e:
            log.warning("%s 走勢失敗：%s", s, e)
    usd, yen = raw.get("USDTWD=X"), raw.pop("JPY=X", None)
    if usd and yen:
        raw["JPYTWD=X"] = {d: usd[d] / yen[d] for d in usd if d in yen}
    out = {}
    for s, pts in raw.items():
        q = quotes.get(s)
        if not q or len(pts) < 100:
            continue
        pts = dict(pts)
        day = trade_day(s, q["time"])
        pts = {d: v for d, v in pts.items() if d < day}
        pts[day] = q["price"]
        series = sorted(pts.items())
        if abs(series[-1][1] / series[-2][1] - 1) > (0.6 if s == "^VIX" else 0.15 if s.endswith("=F") else 0.04):
            log.warning("%s 走勢與現價接不上，這次不顯示走勢", s)
            continue
        out[s] = series
    return out


# ---------- 各國公債 ----------

def us():
    names = {"3 Mo": "3 個月", "2 Yr": "2 年", "5 Yr": "5 年", "10 Yr": "10 年", "30 Yr": "30 年"}
    out = {v: [] for v in names.values()}
    for y in (today().year - 1, today().year):
        body = text("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
                    f"{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
        for r in csv.DictReader(io.StringIO(body)):
            d = datetime.strptime(r["Date"], "%m/%d/%Y").date()
            for k, n in names.items():
                if num(r.get(k)) is not None:
                    out[n].append((d, float(r[k])))
    # 跟芝加哥選擇權交易所的 10 年期殖利率指數互相佐證
    tnx = closes("^TNX")
    d, v = max(out["10 年"])
    if d in tnx and abs(tnx[d] - v) > 0.2:
        raise ValueError(f"美國 10 年期對不起來：{v} / {tnx[d]}")
    return out


def japan():
    base = "https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/"
    out = {"2 年": [], "10 年": [], "30 年": []}
    for u in ("historical/jgbcme_all.csv", "jgbcme.csv"):
        rows = list(csv.reader(io.StringIO(text(base + u))))
        head = next(r for r in rows if r and r[0] == "Date")
        for r in rows:
            if r and re.match(r"20\d\d/\d+/\d+$", r[0]):
                for n, k in (("2 年", "2Y"), ("10 年", "10Y"), ("30 年", "30Y")):
                    v = num(r[head.index(k)])
                    if v is not None:
                        out[n].append((datetime.strptime(r[0], "%Y/%m/%d").date(), v))
    return out


def germany():
    body = text("https://api.statistiken.bundesbank.de/rest/data/BBSIS/D.I.ZST.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A",
                format="csv", lang="en", lastNObservations=400)
    return {"10 年": [(date.fromisoformat(r[0]), float(r[1])) for r in csv.reader(io.StringIO(body))
                     if len(r) > 1 and re.match(r"\d{4}-\d\d-\d\d$", r[0]) and num(r[1]) is not None]}


def uk():
    start = (today() - timedelta(days=380)).strftime("%d/%b/%Y")
    body = text("https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes&Datefrom=" + start
                + "&Dateto=now&SeriesCodes=IUDMNPY&CSVF=TN&UsingCodes=Y&VPD=Y&VFD=N")
    return {"10 年": [(datetime.strptime(r["DATE"], "%d %b %Y").date(), float(r["IUDMNPY"]))
                     for r in csv.DictReader(io.StringIO(body)) if num(r["IUDMNPY"]) is not None]}


def canada():
    body = text("https://www.bankofcanada.ca/valet/observations/BD.CDN.10YR.DQ.YLD/json", recent=270)
    return {"10 年": [(date.fromisoformat(o["d"]), float(o["BD.CDN.10YR.DQ.YLD"]["v"])) for o in json.loads(body)["observations"]
                     if num(o.get("BD.CDN.10YR.DQ.YLD", {}).get("v")) is not None]}


def australia():
    rows = list(csv.reader(io.StringIO(text("https://www.rba.gov.au/statistics/tables/csv/f2-data.csv"))))
    col = next(r for r in rows if r and r[0] == "Title").index("Australian Government 10 year bond")
    return {"10 年": [(datetime.strptime(r[0], "%d-%b-%Y").date(), float(r[col])) for r in rows
                     if r and re.match(r"\d\d-[A-Z][a-z]{2}-\d{4}$", r[0]) and len(r) > col and num(r[col]) is not None]}


def taiwan():
    j = json.loads(text("https://cpx.cbc.gov.tw/API/DataAPI/Get?FileName=EG43M01"))["data"]
    col = [x["data"] for x in j["structure"]["Table1"]].index("十年期政府公債次級市場利率") + 1
    out = []
    for r in j["dataSets"]:
        m = re.match(r"(\d{4})M(\d\d)$", r[0])
        if m and num(r[col]) is not None:
            out.append((date(int(m[1]), int(m[2]), 1), float(r[col])))
    return {"10 年": out}


BONDS = {
    "us": ("美國", us, "美國財政部"), "tw": ("台灣", taiwan, "中央銀行"), "jp": ("日本", japan, "日本財務省"),
    "de": ("德國", germany, "德國央行"), "uk": ("英國", uk, "英國央行"), "ca": ("加拿大", canada, "加拿大央行"),
    "au": ("澳洲", australia, "澳洲央行"),
}


def load_bond(key):
    name, fn, src = BONDS[key]
    monthly = key == "tw"
    out = {}
    for tenor, pts in fn().items():
        since = today() - timedelta(days=1130 if monthly else 372)
        pts = sorted({d: v for d, v in pts if d >= since}.items())
        if len(pts) < (12 if monthly else 100):
            raise ValueError(f"{tenor} 只有 {len(pts)} 筆")
        if (today() - pts[-1][0]).days > (100 if monthly else 21 if key == "au" else 14):
            raise ValueError(f"{tenor} 停在 {pts[-1][0]}")
        if not all(-2 < v < 25 for _, v in pts) or abs(pts[-1][1] - pts[-2][1]) > 1:
            raise ValueError(f"{tenor} 數字不合理")
        out[tenor] = pts
    return {"k": key, "n": name, "src": src, "m": monthly, "s": {t: pack(p) for t, p in out.items()}}


def pack(pts):
    return {"d": [int(d.strftime("%Y%m%d")) for d, _ in pts], "v": [float(f"{v:.5g}") for _, v in pts]}


def old_bonds(page):
    """上一版頁面內嵌的公債資料，當作備援"""
    try:
        with open(page, encoding="utf-8") as f:
            m = re.search(r'<script type="application/json" id="mdata">(.*?)</script>', f.read(), re.S)
        return {b["k"]: b for b in json.loads(m[1])["bonds"]}
    except Exception:
        return {}


def load_bonds(page):
    old = old_bonds(page)

    def one(key):
        try:
            return load_bond(key)
        except Exception as e:
            log.warning("%s公債失敗，%s：%s", BONDS[key][0], "沿用上一版" if key in old else "這次不顯示", e)
            return old.get(key)

    with ThreadPoolExecutor(4) as pool:
        return [b for b in pool.map(one, ORDER) if b]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    for b in load_bonds("docs/index.html"):
        for t, s in b["s"].items():
            print(b["n"], t, len(s["d"]), s["d"][0], "->", s["d"][-1], s["v"][-3:])
