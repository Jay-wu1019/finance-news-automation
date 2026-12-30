#!/usr/bin/env python3
"""在 Windows 主機上安裝與管理雲端辦公室。任何情況都不會把 token 印在畫面或報告裡。"""
import argparse
import base64
import json
import os
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from contextlib import closing
from datetime import datetime
from pathlib import Path

from office import parse_pairs, read_env_file

SOURCE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("OFFICE_HOME") or Path.home() / "CloudOffice")
APP, DATA, BACKUPS = HOME / "app", HOME / "data", HOME / "backups"
CONFIG, DB, LOG = HOME / "office.env", DATA / "office.db", HOME / "office.log"
GUIDE, REPORT = HOME / "新成員加入說明.md", HOME / "安裝報告.txt"
TASK = os.environ.get("OFFICE_TASK") or "CloudOffice"
BOSS, SECRETARY = "老闆", "秘書"
DEFAULT_ROLES = {BOSS: "拍板決策", SECRETARY: "主持・執行・紀錄", "Muse": "與會者", "Antigravity": "與會者"}
FILES = ("office.py", "deploy.py", "smoke_test.py", "install.cmd", "join-guide.md")
OPENING = "辦公室開張"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Stop(Exception):
    """需要停下來告訴使用者的情況。"""


def say(message):
    print(message, flush=True)


def run(cmd, timeout=60, **kw):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                          text=True, encoding="utf-8", errors="replace", timeout=timeout, **kw)


# ---------- Windows ----------

def quote(value):
    return "'" + str(value).replace("'", "''") + "'"


def encode(script):
    return base64.b64encode(script.encode("utf-16-le")).decode()


def powershell(script, timeout=120):
    script = ("$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';"
              "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
              "try{" + script + "}catch{[Console]::Out.WriteLine($_.Exception.Message);exit 1}")
    return run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                "-EncodedCommand", encode(script)], timeout)


def pythonw():
    exe = Path(sys.executable)
    if "WindowsApps" in exe.parts:  # Microsoft Store 版只能從這個別名啟動
        exe = Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "WindowsApps" / "python.exe"
    return exe.with_name("pythonw.exe")


def task_script(user):
    arguments = f'-X utf8 "{APP / "office.py"}" --config "{CONFIG}" --db "{DB}" --log "{LOG}"'
    # 登入時啟動；另外每 5 分鐘檢查一次，程式意外結束會自己拉起來（已在執行時會略過）
    return (f"$a=New-ScheduledTaskAction -Execute {quote(pythonw())} -Argument {quote(arguments)} -WorkingDirectory {quote(APP)};"
            f"$t=New-ScheduledTaskTrigger -AtLogOn -User {quote(user)};"
            "$t.Repetition=(New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5)).Repetition;"
            f"$p=New-ScheduledTaskPrincipal -UserId {quote(user)} -LogonType Interactive -RunLevel Limited;"
            "$s=New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
            "-StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1);"
            f"Register-ScheduledTask -TaskName {quote(TASK)} -Action $a -Trigger $t -Principal $p -Settings $s -Force | Out-Null")


def register_task():
    user = run(["whoami.exe"]).stdout.strip()
    script = task_script(user)
    result = powershell(script)
    if result.returncode == 0:
        return
    say("建立自動啟動需要系統管理員權限，請在跳出的視窗按「是」。")
    result = powershell("$p=Start-Process powershell.exe -Verb RunAs -Wait -PassThru -WindowStyle Hidden -ArgumentList "
                        + quote("-NoProfile -ExecutionPolicy Bypass -EncodedCommand " + encode("$ErrorActionPreference='Stop';" + script))
                        + ";exit $p.ExitCode", 300)
    if result.returncode:
        raise Stop(f"無法建立自動啟動：{result.stdout.strip()}")


def task_exists():
    return powershell(f"Get-ScheduledTask -TaskName {quote(TASK)} | Out-Null").returncode == 0


def task_start():
    result = powershell(f"Start-ScheduledTask -TaskName {quote(TASK)}")
    if result.returncode:
        raise Stop(f"無法啟動排程工作：{result.stdout.strip()}")


def task_stop():
    result = powershell(f"Stop-ScheduledTask -TaskName {quote(TASK)}")
    if result.returncode:
        raise Stop(f"無法停止排程工作：{result.stdout.strip()}")


def protect(path):
    """只有目前登入的帳號與系統讀得到（裡面有 token）。"""
    match = re.search(r"S-1-[\d-]+", run(["whoami.exe", "/user", "/fo", "csv", "/nh"]).stdout)
    if not match:
        raise Stop("查不到目前帳號，無法設定資料夾權限")
    result = run(["icacls.exe", str(path), "/inheritance:r", "/grant:r", f"*{match[0]}:(OI)(CI)F", "*S-1-5-18:(OI)(CI)F"])
    if result.returncode:
        raise Stop(f"無法設定資料夾權限：{result.stdout.strip()}")


# ---------- 設定 ----------

def load_config():
    values = read_env_file(CONFIG) if CONFIG.exists() else {}
    return parse_pairs(values.get("OFFICE_TOKENS")), parse_pairs(values.get("OFFICE_ROLES")), int(values.get("OFFICE_PORT") or 0)


def save_config(tokens, roles, port):
    join = lambda pairs: ",".join(f"{k}:{v}" for k, v in pairs.items())
    text = ("# 這個檔案含有 token，不要外傳。改完存檔就會生效，不必重啟（OFFICE_PORT 除外）。\n"
            f"OFFICE_TOKENS={join(tokens)}\nOFFICE_ROLES={join(roles)}\nOFFICE_BOSS={BOSS}\nOFFICE_PORT={port}\n")
    temp = CONFIG.with_suffix(".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, CONFIG)


def new_token():
    return secrets.token_urlsafe(32)


def free_port():
    for port in range(8765, 8800):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise Stop("8765 到 8799 的埠都被占用")


# ---------- 連線檢查 ----------

def fetch(url, body=None, token=None, timeout=15):
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "X-Office-Verify": "1"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, json.dumps(body).encode() if body is not None else None, headers)
    try:
        with OPENER.open(req, timeout=timeout) as res:
            return res.status, res.read()
    except urllib.error.HTTPError as err:
        with err:
            return err.code, err.read()


def health(base):
    try:
        status, body = fetch(base + "/health", timeout=10)
        data = json.loads(body)
        return data if status == 200 and data.get("service") == "cloud-office" else None
    except (OSError, ValueError):
        return None


def wait_health(base, alive=True, seconds=40):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        data = health(base)
        if bool(data) == alive:
            return data or True
        time.sleep(0.5)
    return None


def call(base, token, tool, **args):
    status, body = fetch(base + "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": tool, "arguments": args}}, token)
    if status != 200:
        raise Stop(f"{tool} 回應 HTTP {status}")
    result = json.loads(body)["result"]
    if result["isError"]:
        raise Stop(result["content"][0]["text"])
    return json.loads(result["content"][0]["text"])


def check_access(base, tokens):
    if not health(base):
        raise Stop("健康檢查沒有回應")
    probe = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    for bad in (None, "wrong-token"):
        status = fetch(base + "/mcp", probe, bad)[0]
        if status != 401:
            raise Stop(f"沒有正確 token 卻回應 HTTP {status}，應該是 401")
    for name, token in tokens.items():
        if call(base, token, "office_status")["you"] != name:
            raise Stop(f"「{name}」的 token 對應到錯誤的身分")


def opening(base, tokens):
    """開張會議只建一次；之後只讀回來確認。"""
    host = tokens.get(SECRETARY) or tokens[BOSS]
    find = lambda: next((m for m in call(base, host, "meeting_list")["meetings"] if m["title"] == OPENING), None)
    fresh = not find() and call(base, host, "office_status")["counts"]["meetings"] == 0
    if fresh:
        mid = call(base, host, "meeting_create", title=OPENING, agenda="大家加入後，先呼叫 office_status 確認身分，再到這裡報到。")["id"]
        call(base, host, "message_post", meeting_id=mid,
             content="辦公室開張了。加入的成員請在這裡報到：說明你是誰、可以負責什麼。（這則由安裝程式以秘書身分發出）")
        call(base, host, "memory_write", title="辦公室開張",
             content="檢查節奏：討論中每 3 分鐘，超過 2 小時沒新內容改每 30 分鐘，凌晨 1 點到早上 8 點不檢查。花錢、對外發布、刪除要老闆拍板。",
             tags="約定")
    meeting = find()
    if not meeting:
        return "開張會議已被刪除或改名，略過讀回檢查"
    if not call(base, host, "message_list", meeting_id=meeting["id"])["messages"]:
        raise Stop("開張會議讀不到訊息")
    if fresh and not call(base, tokens[BOSS], "memory_search", query="辦公室開張")["memories"]:
        raise Stop("讀不到共享記憶")
    return "已開會、發言、寫共享記憶並讀回" if fresh else "先前建立的開張會議與訊息讀得到"


# ---------- Tailscale ----------

def tailscale():
    fixed = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tailscale" / "tailscale.exe"
    return shutil.which("tailscale") or (str(fixed) if fixed.exists() else None)


def try_json(cmd):
    try:
        return json.loads(run(cmd).stdout)
    except (ValueError, OSError, subprocess.TimeoutExpired):
        return {}


def connect_tailscale(port):
    """回傳（網址或 None, 還需要本人處理的事）。只用 Serve，絕不開 Funnel。"""
    exe = tailscale()
    if not exe and shutil.which("winget"):
        say("正在安裝 Tailscale，如果跳出權限視窗請按「是」。")
        try:
            subprocess.run(["winget", "install", "-e", "--id", "Tailscale.Tailscale", "--accept-package-agreements",
                            "--accept-source-agreements"], timeout=900)
        except (OSError, subprocess.TimeoutExpired):
            pass
        exe = tailscale()
    if not exe:
        return None, ["安裝 Tailscale：https://tailscale.com/download/windows"]
    status = try_json([exe, "status", "--json"])
    if status.get("BackendState") != "Running":
        return None, ["點螢幕右下角的 Tailscale 圖示，按 Log in，用你的帳號登入"]
    todo = []
    if not (status.get("CurrentTailnet") or {}).get("MagicDNSEnabled"):
        todo.append("打開 https://login.tailscale.com/admin/dns ，在 MagicDNS 區塊按 Enable MagicDNS")
    if not status.get("CertDomains"):
        todo.append("打開 https://login.tailscale.com/admin/dns ，在最下面 HTTPS Certificates 區塊按 Enable HTTPS")
    if todo:
        return None, todo
    host, target = status["Self"]["DNSName"].rstrip("."), f"http://127.0.0.1:{port}"
    config = try_json([exe, "serve", "status", "--json"])
    public = 443
    for public in (443, 8443):
        web = (config.get("Web") or {}).get(f"{host}:{public}")
        tcp = (config.get("TCP") or {}).get(str(public))
        if not tcp and not web or web and {k: v.get("Proxy") for k, v in web.get("Handlers", {}).items()} == {"/": target}:
            break
    else:
        return None, ["這台電腦的 Tailscale Serve 443 和 8443 都已有其他用途，請告訴我要讓出哪一個"]
    try:
        result = run([exe, "serve", "--bg", f"--https={public}", target], 45)
        output, code = result.stdout, result.returncode
    except subprocess.TimeoutExpired as exc:
        output, code = exc.stdout or b"", 1
        output = output.decode("utf-8", "replace") if isinstance(output, bytes) else output
    if code:
        link = re.search(r"https://login\.tailscale\.com/\S+", output)
        return None, [f"打開 {link[0]} 啟用 Serve（不要開 Funnel）" if link else f"Tailscale Serve 設定失敗：{output.strip()[-400:]}"]
    after = try_json([exe, "serve", "status", "--json"])
    if (after.get("AllowFunnel") or {}).get(f"{host}:{public}"):
        run([exe, "serve", f"--https={public}", "off"])
        return None, [f"{public} 埠原本開著 Funnel（公開網路），我已撤回辦公室。請先關閉 Funnel 再執行一次"]
    base = f"https://{host}" + ("" if public == 443 else f":{public}")
    say("正在等待 HTTPS 憑證，第一次可能要一分鐘。")
    curl = shutil.which("curl.exe")
    for _ in range(12):
        if curl:  # 讓 Windows 先下載根憑證，Python 才驗證得過
            run([curl, "-s", "-m", "20", base + "/health"])
        if health(base):
            return base, []
        time.sleep(5)
    return None, [f"HTTPS 網址還沒有回應（{base}/health），過幾分鐘再執行一次"]


# ---------- 指令 ----------

def copy_app(source, target):
    target.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        shutil.copy2(source / name, target / name)
    shutil.copytree(source / "web", target / "web", dirs_exist_ok=True)


def backup_db(folder):
    if DB.exists():
        folder.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(DB)) as src, closing(sqlite3.connect(folder / "office.db")) as dst:
            src.backup(dst)


def stamp():
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def install(opts):
    if SOURCE == APP:
        raise Stop("請從新版的安裝資料夾執行 install.cmd")
    say("1/6 用臨時資料試跑")
    test = run([sys.executable, "-X", "utf8", str(SOURCE / "smoke_test.py")], 300)
    if test.returncode:
        raise Stop("煙霧測試沒有通過，主機上沒有做任何更動：\n" + test.stdout[-3000:])
    say("    " + (re.search(r"Ran \d+ tests", test.stdout) or ["通過"])[0] + "，全部通過")

    say("2/6 建立資料夾與 token（只存在這台電腦）")
    HOME.mkdir(parents=True, exist_ok=True)
    protect(HOME)
    DATA.mkdir(exist_ok=True)
    tokens, roles, port = load_config()
    if not tokens:
        roles = dict(DEFAULT_ROLES)
        tokens = {name: new_token() for name in DEFAULT_ROLES}
    port = port or free_port()
    save_config(tokens, roles, port)
    base = f"http://127.0.0.1:{port}"

    say("3/6 備份舊版並安裝新版")
    upgrading, saved = APP.exists(), BACKUPS / stamp()
    if upgrading:
        shutil.copytree(APP, saved / "app")
        backup_db(saved)
        say(f"    舊版已備份到 {saved}")
    if task_exists():
        task_stop()
        if not wait_health(base, alive=False):
            raise Stop("舊的辦公室停不下來，請重新開機後再試")
    copy_app(SOURCE, APP)
    (HOME / "office.cmd").write_bytes(b'@call "%~dp0app\\install.cmd" %*\r\n')

    say("4/6 設定登入時自動啟動，並用它啟動")
    try:
        register_task()
        task_start()
        if not wait_health(base):
            raise Stop(f"辦公室沒有啟動，記錄在 {LOG}")
        check_access(base, tokens)
        opened = opening(base, tokens)
    except Exception:
        if upgrading:
            say("新版有問題，正在還原舊版")
            task_stop()
            wait_health(base, alive=False)
            shutil.rmtree(APP)
            shutil.copytree(saved / "app", APP)
            task_start()
        raise

    say("5/6 停掉再用自動啟動機制重啟一次")
    before = health(base)["started_at"]
    restart(base)
    if health(base)["started_at"] == before:
        raise Stop("重啟沒有生效")
    check_access(base, tokens)
    opening(base, tokens)

    say("6/6 接上 Tailscale 私人網路")
    url, todo = (None, ["這次略過 Tailscale"]) if opts.no_tailscale else connect_tailscale(port)
    if url:
        check_access(url, tokens)
    write_guide(url)
    awake = keep_awake(opts)
    report(url, todo, tokens, opened, awake)


def restart(base):
    task_stop()
    if not wait_health(base, alive=False):
        raise Stop("辦公室停不下來")
    task_start()
    if not wait_health(base):
        raise Stop(f"重啟後沒有回應，記錄在 {LOG}")


def keep_awake(opts):
    if opts.yes:
        return "沒有更動睡眠設定"
    if input("要讓這台電腦插電時不自動睡眠嗎？睡眠時大家都連不上辦公室。(y/N) ").strip().lower() != "y":
        return "沒有更動睡眠設定，電腦睡眠時辦公室會連不上"
    done = [run(["powercfg.exe", "/change", key, "0"]).returncode == 0 for key in ("standby-timeout-ac", "hibernate-timeout-ac")]
    return "已設定插電時不自動睡眠" if all(done) else "睡眠設定沒有改成功，請到 Windows 設定 > 系統 > 電源調整"


def write_guide(url):
    text = (SOURCE / "join-guide.md").read_text(encoding="utf-8")
    GUIDE.write_text(text.replace("{{URL}}", (url or "https://<主機名>.<tailnet>.ts.net") + "/mcp"), encoding="utf-8-sig")


def report(url, todo, tokens, opened, awake):
    lines = [f"雲端辦公室安裝報告　{datetime.now():%Y-%m-%d %H:%M}", "",
             f"辦公室網址：{url or '還沒有，見下方「還要你做的事」'}", f"成員：{'、'.join(tokens)}", "",
             "狀態", "  程式測過：是", "  主機上跑著：是", f"  開張檢查：{opened}",
             "  會自動啟動：是，已建立登入時啟動的排程工作，並用它停掉再啟動一次成功（沒有真的登出或重開機）",
             "  認證：是，沒帶或帶錯 token 回 401，每位成員的身分都正確",
             f"  私人網址：{'從這台主機連得到，HTTPS 正常；請再用另一台裝置打開一次確認' if url else '還沒接上'}",
             f"  睡眠：{awake}", "", f"加入說明：{GUIDE}", f"管理選單：{HOME / 'office.cmd'}（複製 token、新增成員、備份）"]
    if todo:
        lines += ["", "還要你做的事（做完再執行一次 install.cmd，資料和 token 會保留）"] + [f"  {i}. {t}" for i, t in enumerate(todo, 1)]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    say("\n" + "\n".join(lines))


def pick(tokens):
    names = list(tokens)
    for i, name in enumerate(names, 1):
        say(f"  {i}. {name}")
    answer = input("哪一位？輸入數字：").strip()
    if not answer.isdecimal() or not 1 <= int(answer) <= len(names):
        raise Stop("沒有這個選項")
    return names[int(answer) - 1]


def copy_token(tokens):
    name = pick(tokens)
    result = subprocess.run(["clip.exe"], input=tokens[name].encode("ascii"))
    if result.returncode:
        raise Stop("無法複製到剪貼簿")
    say(f"「{name}」的 token 已複製到剪貼簿。貼好之後，請再隨便複製一段文字把它蓋掉。")


def connect_claude(tokens, port):
    """把秘書接到這台電腦的 Claude Code（使用者層級設定，每個專案都能用）。同一台電腦直接走本機，不必經過 Tailscale。"""
    if SECRETARY not in tokens:
        raise Stop("名單裡沒有秘書")
    base = f"http://127.0.0.1:{port}"
    check_access(base, {SECRETARY: tokens[SECRETARY]})
    path = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home()) / ".claude.json"
    config = {}
    if path.exists():
        try:
            config = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError:
            raise Stop(f"{path} 的格式有問題，我沒有更動它") from None
    servers = config.setdefault("mcpServers", {}) if isinstance(config, dict) else None
    if not isinstance(servers, dict):
        raise Stop(f"{path} 的格式有問題，我沒有更動它")
    old = servers.get("office")
    if old and not re.match(r"http://127\.0\.0\.1:|https://[^/]+\.ts\.net[:/]", str(old.get("url"))):
        raise Stop("Claude Code 已經有另一個叫 office 的連線，我沒有更動它")
    if path.exists():
        folder = BACKUPS / stamp()
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, folder / "claude.json")
    servers["office"] = {"type": "http", "url": base + "/mcp", "headers": {"Authorization": f"Bearer {tokens[SECRETARY]}"}}
    temp = path.with_name(".claude.json.office-tmp")
    temp.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)
    say("秘書已接到這台電腦的 Claude Code。請重新打開 Claude，在「本機」開一個新對話。")


def menu(_opts):
    tokens, roles, port = load_config()
    if not tokens:
        raise Stop("還沒有安裝辦公室")
    base = f"http://127.0.0.1:{port}"
    say("1. 複製某位成員的 token\n2. 新增成員\n3. 換一組 token（外流時用）\n4. 備份資料\n5. 重新啟動\n6. 檢查狀態\n"
        "7. 把秘書接到這台電腦的 Claude Code（請先完全關閉 Claude）")
    choice = input("要做什麼？輸入數字：").strip()
    if choice == "1":
        copy_token(tokens)
    elif choice == "2":
        name = input("新成員的名字：").strip()
        role = input("角色（直接按 Enter 為「與會者」）：").strip() or "與會者"
        if not name or name in tokens or len(name) > 50 or set(name + role) & set(":,#=\r\n"):
            raise Stop("名字不能空白、重複，也不能含有 : , # =")
        tokens[name], roles[name] = new_token(), role
        save_config(tokens, roles, port)
        say(f"已加入「{name}」，立即生效。用選項 1 複製 token。")
    elif choice == "3":
        name = pick(tokens)
        tokens[name] = new_token()
        save_config(tokens, roles, port)
        say(f"「{name}」的舊 token 已失效，用選項 1 複製新的。" + ("秘書請再執行一次選項 7。" if name == SECRETARY else ""))
    elif choice == "4":
        folder = BACKUPS / stamp()
        backup_db(folder)
        say(f"已備份到 {folder}")
    elif choice == "5":
        restart(base)
        say("已重新啟動")
    elif choice == "6":
        check_access(base, tokens)
        say(f"辦公室正常，{len(tokens)} 位成員的身分都正確")
    elif choice == "7":
        connect_claude(tokens, port)
    else:
        raise Stop("沒有這個選項")


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description="安裝與管理雲端辦公室")
    parser.add_argument("command", nargs="?", choices=["install", "menu"], default="menu" if SOURCE == APP else "install")
    parser.add_argument("--yes", action="store_true", help="不詢問，保留目前的睡眠設定")
    parser.add_argument("--no-tailscale", action="store_true", help="只裝本機，不接私人網路")
    opts = parser.parse_args()
    if os.name != "nt":
        say("這支安裝程式只支援 Windows")
        return 1
    try:
        {"install": install, "menu": menu}[opts.command](opts)
        return 0
    except (Stop, OSError, ValueError, subprocess.SubprocessError) as exc:
        say(f"\n停止：{exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
