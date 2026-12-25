"""
錢往哪裡走：三大法人、漲跌家數、成交金額、融資餘額、櫃買指數。
全部取自證交所與櫃買中心，都是收盤後資料；每一項各自標示日期，抓不到或加總對不起來就顯示「暫無」。
"""

import logging
import time
from datetime import datetime, timedelta, timezone

import requests

log = logging.getLogger(__name__)
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"}
RWD = "https://www.twse.com.tw/rwd/zh/"
TPE = timezone(timedelta(hours=8))


def get(url, **params):
    waits = (4, 10, 20)  # 證交所網站常斷線（connection reset），多等幾次再放棄
    for i in range(len(waits) + 1):
        try:
            time.sleep(1.1)  # 證交所網站有流量限制，每次間隔至少 1 秒
            r = requests.get(url, headers=HEADERS, params=params or None, timeout=40)
            r.raise_for_status()
            return r.json()
        except Exception:
            if i == len(waits):
                raise
            time.sleep(waits[i])


def rwd(path, **params):
    j = get(RWD + path, response="json", **params)
    if j.get("stat") != "OK":
        raise ValueError(j.get("stat"))
    return j


def num(v):
    return float(str(v).replace(",", ""))


def ymd(t):
    d = datetime.strptime(t, "%Y%m%d").date()
    if (datetime.now(TPE).date() - d).days > 14:
        raise ValueError(f"資料停在 {d}")
    return d


def load_days():
    """每日成交金額與加權指數，由舊到新，至少涵蓋兩個月"""
    today = datetime.now(TPE).date()
    prev = today.replace(day=1) - timedelta(days=1)
    before = prev.replace(day=1) - timedelta(days=1)
    out = {}
    for m in (before, prev, today):
        try:
            rows = rwd("afterTrading/FMTQIK", date=m.strftime("%Y%m01"))["data"]
        except ValueError:  # 月初第一個交易日收盤前，當月還沒有資料
            continue
        for r in rows:
            y, mo, d = r[0].split("/")
            close, chg = num(r[4]), num(r[5])
            out[f"{int(y) + 1911}{mo}{d}"] = {"value": num(r[2]), "pct": chg / (close - chg) * 100}
    days = sorted(out.items())
    ymd(days[-1][0])
    return days


def institutions(day=None):
    j = rwd("fund/BFI82U", type="day", **({"dayDate": day} if day else {}))
    v = {r[0]: num(r[3]) for r in j["data"]}
    foreign = sum(x for k, x in v.items() if k.startswith("外資及陸資"))
    trust = v["投信"]
    dealer = sum(x for k, x in v.items() if k.startswith("自營商"))
    if abs(foreign + trust + dealer - v["合計"]) > 10:
        raise ValueError("三大法人加總不符")
    return {"date": ymd(j["date"]), "raw": j["date"], "foreign": foreign / 1e8, "trust": trust / 1e8, "dealer": dealer / 1e8, "total": v["合計"] / 1e8}


def load_institutions(days):
    now = institutions()
    past = [d for d, _ in days if d < now["raw"]][-4:]
    now["week"] = [institutions(d) for d in past] + [dict(now)]
    return now


def load_breadth(days):
    j = rwd("afterTrading/MI_INDEX", type="MS")
    t = next(t for t in j["tables"] if t.get("title") == "漲跌證券數合計")
    col = t["fields"].index("股票")
    v = {r[0][:2]: int(num(r[col].split("(")[0])) for r in t["data"]}
    if v["上漲"] + v["下跌"] + v["持平"] < 500:
        raise ValueError("漲跌家數太少")
    return {"date": ymd(j["date"]), "up": v["上漲"], "down": v["下跌"], "flat": v["持平"], "index": dict(days).get(j["date"], {}).get("pct")}


def load_turnover(days):
    d, now = days[-1]
    past = [x["value"] for _, x in days[-21:-1]]
    if len(past) < 20:
        raise ValueError("成交金額歷史不足")
    return {"date": ymd(d), "value": now["value"] / 1e8, "avg": sum(past) / 20 / 1e8}


def margin(day=None):
    j = rwd("marginTrading/MI_MARGN", selectType="MS", **({"date": day} if day else {}))
    r = next(r for r in j["tables"][0]["data"] if r[0].startswith("融資金額"))
    buy, sell, repay, prev, now = map(num, r[1:6])
    if abs(prev + buy - sell - repay - now) > 10:
        raise ValueError("融資餘額加總不符")
    return j["date"], now / 1e5, prev / 1e5


def load_margin(days):
    d, now, prev = margin()
    past = [x for x, _ in days if x < d]
    old = margin(past[-20])[1] if len(past) >= 20 else None
    return {"date": ymd(d), "value": now, "change": now - prev, "month": old}


def load_otc(days):
    r = get("https://www.tpex.org.tw/openapi/v1/tpex_index")[-1]
    close, chg = num(r["Close"]), num(r["Change"])
    p = chg / (close - chg) * 100
    if abs(p) > 10.5:
        raise ValueError("櫃買指數漲跌幅不合理")
    return {"date": ymd(r["Date"]), "value": close, "pct": p, "index": dict(days).get(r["Date"], {}).get("pct")}


def load():
    try:
        days = load_days()
    except Exception as e:
        log.warning("成交資料失敗：%s", e)
        days = []
    out = {}
    for key, fn in (("inst", load_institutions), ("breadth", load_breadth), ("turnover", load_turnover), ("margin", load_margin), ("otc", load_otc)):
        try:
            out[key] = fn(days)
        except Exception as e:
            log.warning("%s 失敗：%s", fn.__name__, e)
    return out


# ---------- 顯示 ----------

def cls(v):
    return "up" if v > 0 else "down" if v < 0 else "flat"


def yi(v):
    return f"{abs(v):,.0f}" if abs(v) >= 10 else f"{abs(v):.1f}"


def net(v):
    return "買賣相當" if abs(v) < 0.05 else f'{"買超" if v > 0 else "賣超"} {yi(v)} 億'


def md(d):
    return f"{d.month}/{d.day}"


def how(text, extra=""):
    return f"<details><summary>怎麼看</summary><p>{text}</p>{extra}</details>"


def missing(name):
    return f'<div class="fi"><h3>{name}</h3><p class="fv">暫無</p></div>'


def inst_block(x):
    if not x:
        return missing("三大法人")
    who = [("外資", x["foreign"]), ("投信", x["trust"]), ("自營商", x["dealer"])]
    top = max(abs(v) for _, v in who) or 1
    rows = "".join(f'<li><b>{n}</b><span class="track both"><i class="{cls(v)}" style="width:{abs(v) / top * 50:.1f}%"></i></span>'
                   f'<span class="p {cls(v)}">{net(v)}</span></li>' for n, v in who)
    run = 0
    for w in reversed(x["week"]):
        if w["foreign"] * x["foreign"] <= 0:
            break
        run += 1
    side = "買超" if x["foreign"] > 0 else "賣超"
    say = f'三大法人合計{net(x["total"])}。' + (f'外資已經連續 {run} 個交易日{side}。' if 1 < run < 5 else f'外資至少連續 5 個交易日{side}。' if run >= 5 else "")
    week = "".join(f'<tr><th scope="row">{md(w["date"])}</th>' + "".join(f'<td class="{cls(w[k])}">{"+" if w[k] > 0 else "−" if w[k] < 0 else ""}{yi(w[k])}</td>' for k in ("foreign", "trust", "dealer")) + "</tr>"
                   for w in reversed(x["week"]))
    table = f'<table><thead><tr><th>單位：億元</th><th>外資</th><th>投信</th><th>自營商</th></tr></thead><tbody>{week}</tbody></table>'
    return (f'<div class="fi wide"><h3>三大法人<small>{md(x["date"])}</small></h3><ul class="inst">{rows}</ul><p>{say}</p>'
            + how("法人就是拿大筆資金投資的機構。外資是國外資金，投信是國內基金公司，自營商是證券公司自己的錢。買超代表買的比賣的多。它只說明錢當天往哪邊走，不能用來預測明天漲跌。", table) + "</div>")


def breadth_block(x):
    if not x:
        return missing("漲跌家數")
    n = x["up"] + x["down"] + x["flat"]
    i = x["index"]
    if i is None:
        say = f'每 10 檔約有 {x["up"] / n * 10:.0f} 檔上漲。'
    elif i < 0 and x["up"] / n >= 0.35:
        say = f'大盤跌 {abs(i):.2f}%，但每 10 檔仍約有 {x["up"] / n * 10:.0f} 檔上漲。'
    elif i > 0 and x["down"] / n >= 0.35:
        say = f'大盤漲 {i:.2f}%，但每 10 檔仍約有 {x["down"] / n * 10:.0f} 檔下跌。'
    else:
        say = f'大盤{"漲" if i > 0 else "跌"} {abs(i):.2f}%，多數股票方向相同。' if (x["up"] - x["down"]) * i > 0 else f'大盤{"漲" if i > 0 else "跌"} {abs(i):.2f}%，每 10 檔約有 {x["up"] / n * 10:.0f} 檔上漲。'
    seg = "".join(f'<i class="{c}" style="flex:{v}"></i>' for c, v in (("up", x["up"]), ("flat", x["flat"]), ("down", x["down"])))
    return (f'<div class="fi wide"><h3>漲跌家數<small>{md(x["date"])}</small></h3><div class="split" aria-hidden="true">{seg}</div>'
            f'<p class="splitn"><span class="up">漲 {x["up"]} 檔</span><span>平 {x["flat"]} 檔</span><span class="down">跌 {x["down"]} 檔</span></p><p>{say}</p>'
            + how("大盤指數受台積電這類大公司影響很大，所以指數跌，不代表你手上的股票也跌。漲跌家數讓你看到多數股票的狀況。這裡只算上市股票。") + "</div>")


def turnover_block(x):
    if not x:
        return missing("成交金額")
    d = (x["value"] / x["avg"] - 1) * 100
    say = "和近 20 個交易日平均差不多。" if abs(d) < 5 else f'比近 20 個交易日平均{"多" if d > 0 else "少"} {abs(d):.0f}%，市場比較{"熱絡" if d > 0 else "冷清"}。'
    return (f'<div class="fi"><h3>成交金額<small>{md(x["date"])}</small></h3><p class="fv">{x["value"]:,.0f} 億</p><p>{say}</p>'
            + how("一整天所有上市股票買賣的總金額。金額大，代表參與的人多、意見分歧也可能大；金額小，代表很多人在觀望。") + "</div>")


def margin_block(x):
    if not x:
        return missing("融資餘額")
    c = x["change"]
    say = "和前一天差不多。" if abs(c) < 0.5 else f'比前一天{"增加" if c > 0 else "減少"} {yi(c)} 億。'
    if x["month"]:
        m = (x["value"] / x["month"] - 1) * 100
        say += "和 20 個交易日前差不多。" if abs(m) < 1 else f'比 20 個交易日前{"多" if m > 0 else "少"} {abs(m):.0f}%。'
    return (f'<div class="fi"><h3>融資餘額<small>{md(x["date"])}</small></h3><p class="fv">{x["value"]:,.0f} 億</p><p>{say}</p>'
            + how("投資人向券商借錢買股票、還沒還的總額。借錢投資會放大賺賠，股價跌太多時還可能被迫賣出，所以餘額很高又遇到大跌，波動容易變大。當天數字之後可能小幅調整。") + "</div>")


def otc_block(x):
    if not x:
        return missing("櫃買指數")
    p, i = x["pct"], x["index"]
    if i is None:
        say = "中小型公司比較多的市場。"
    elif abs(p - i) < 0.3:
        say = f"大盤同一天{'漲' if i > 0 else '跌'} {abs(i):.2f}%，兩邊差不多。"
    else:
        say = f"大盤同一天{'漲' if i > 0 else '跌'} {abs(i):.2f}%，中小型股表現比較{'好' if p > i else '弱'}。"
    arrow = "▲" if p > 0 else "▼" if p < 0 else "—"
    return (f'<div class="fi"><h3>櫃買指數<small>{md(x["date"])}</small></h3><p class="fv">{x["value"]:,.2f}<span class="{cls(p)}">{arrow} {abs(p):.2f}%</span></p><p>{say}</p>'
            + how("上櫃股票的整體表現，中小型公司比較多。拿來和大盤比，可以看出錢偏向大公司還是中小型公司。") + "</div>")


def block(x):
    if not x:
        return ""
    return (f'<section class="band flow" id="flow"><h2>錢往哪裡走</h2><p class="note">台股收盤後的官方資料，不是盤中即時數字</p>'
            f'<div class="fg">{inst_block(x.get("inst"))}{breadth_block(x.get("breadth"))}</div>'
            f'<div class="fg three3">{turnover_block(x.get("turnover"))}{margin_block(x.get("margin"))}{otc_block(x.get("otc"))}</div></section>')


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    for k, v in load().items():
        print(k, v)
