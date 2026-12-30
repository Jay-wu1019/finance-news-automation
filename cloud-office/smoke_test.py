#!/usr/bin/env python3
"""煙霧測試：用臨時資料夾與臨時 token 啟動一份辦公室，逐項檢查。不會碰到正式資料。"""
import json
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAMES = ["老闆", "秘書", "Muse", "Antigravity"]
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100


def http(url, body=None, headers=None, method=None):
    if body is not None and not isinstance(body, bytes):
        body = json.dumps(body).encode()
    req = urllib.request.Request(url, body, headers or {}, method=method)
    try:
        with OPENER.open(req, timeout=15) as res:
            return res.status, res.headers, res.read()
    except urllib.error.HTTPError as err:
        with err:
            return err.code, err.headers, err.read()


class OfficeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.tokens = {n: secrets.token_urlsafe(32) for n in NAMES}
        cls.write_config(cls.tokens)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            cls.port = s.getsockname()[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.start()

    @classmethod
    def write_config(cls, tokens):
        (cls.dir / "office.env").write_text("OFFICE_TOKENS=" + ",".join(f"{n}:{t}" for n, t in tokens.items()), encoding="utf-8")

    @classmethod
    def start(cls):
        env = {k: v for k, v in os.environ.items() if not k.startswith("OFFICE_")}
        cls.proc = subprocess.Popen([sys.executable, "-X", "utf8", str(HERE / "office.py"), "--config", str(cls.dir / "office.env"),
                                     "--db", str(cls.dir / "office.db"), "--port", str(cls.port), "--log", str(cls.dir / "log.txt")], env=env)
        for _ in range(300):
            try:
                if http(cls.base + "/health")[0] == 200:
                    return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("臨時辦公室沒有啟動")

    @classmethod
    def stop(cls):
        cls.proc.terminate()
        cls.proc.wait(10)

    @classmethod
    def tearDownClass(cls):
        cls.stop()
        cls.tmp.cleanup()

    def auth(self, who):
        return {"Authorization": f"Bearer {self.tokens[who]}", "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream"}

    def rpc(self, who, method, params=None):
        status, _, body = http(self.base + "/mcp", {"jsonrpc": "2.0", "id": 7, "method": method, "params": params or {}}, self.auth(who))
        self.assertEqual(status, 200)
        return json.loads(body)

    def ok(self, who, tool, **args):
        result = self.rpc(who, "tools/call", {"name": tool, "arguments": args})["result"]
        self.assertFalse(result["isError"], result)
        return json.loads(result["content"][0]["text"])

    def fail(self, who, tool, **args):
        result = self.rpc(who, "tools/call", {"name": tool, "arguments": args})["result"]
        self.assertTrue(result["isError"], result)
        return result["content"][0]["text"]

    def test_auth(self):
        call = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic x"}, {"Cookie": "office_session=a.b.c"}):
            self.assertEqual(http(self.base + "/mcp", call, headers)[0], 401)
            self.assertEqual(http(self.base + "/mcp", None, headers)[0], 401)
            self.assertEqual(http(self.base + "/api/state", None, headers)[0], 401)
            self.assertEqual(http(self.base + "/api/avatar/Muse", None, headers)[0], 401)
            self.assertEqual(http(self.base + "/api/call", {}, {"X-Office": "1", **headers})[0], 401)
        for name in NAMES:
            self.assertEqual(self.ok(name, "office_status")["you"], name)
        self.assertEqual(http(self.base + "/mcp", None, self.auth("Muse"))[0], 405)
        self.assertEqual(http(self.base + "/mcp", call, {**self.auth("Muse"), "Origin": "https://evil.example"})[0], 403)

    def test_protocol(self):
        init = self.rpc("Muse", "initialize", {"protocolVersion": "2025-06-18"})["result"]
        self.assertEqual(init["protocolVersion"], "2025-06-18")
        self.assertIn("Muse", init["instructions"])
        status, _, body = http(self.base + "/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"}, self.auth("Muse"))
        self.assertEqual((status, body), (202, b""))
        names = {t["name"] for t in self.rpc("Muse", "tools/list")["result"]["tools"]}
        self.assertLessEqual({"office_status", "meeting_create", "meeting_list", "meeting_close", "meeting_delete", "message_post",
                              "message_list", "task_create", "task_list", "task_update", "memory_write", "memory_search",
                              "decision_create", "decision_list"}, names)
        self.assertEqual(self.rpc("Muse", "nope")["error"]["code"], -32601)
        self.assertEqual(http(self.base + "/mcp", b"{bad", self.auth("Muse"))[0], 400)

    def test_meeting_flow(self):
        mid = self.ok("秘書", "meeting_create", title="測試會議", agenda="議題")["id"]
        first = self.ok("秘書", "message_post", meeting_id=mid, content="第一則")["id"]
        self.assertIn("不支援", self.fail("Muse", "message_post", meeting_id=mid, content="x", author="老闆"))
        second = self.ok("Muse", "message_post", meeting_id=mid, content="第二則")
        self.assertEqual(second["author"], "Muse")
        page = self.ok("老闆", "message_list", meeting_id=mid, limit=1)
        self.assertTrue(page["has_more"])
        self.assertEqual(page["read_positions"]["老闆"], first)
        rest = self.ok("老闆", "message_list", meeting_id=mid, since_id=first)
        self.assertEqual([m["content"] for m in rest["messages"]], ["第二則"])
        self.assertEqual(rest["read_positions"]["老闆"], second["id"])
        self.assertIn(mid, [u["meeting_id"] for u in self.ok("Antigravity", "office_status")["unread"]])
        task = self.ok("老闆", "task_create", title="任務", assignee="Muse", meeting_id=mid)["id"]
        self.assertIn("必填", self.fail("秘書", "meeting_close", meeting_id=mid, conclusion="  "))
        closed = self.ok("秘書", "meeting_close", meeting_id=mid, conclusion="就這樣")
        self.fail("Muse", "message_post", meeting_id=mid, content="太晚了")
        self.assertIn("只有老闆", self.fail("秘書", "meeting_delete", meeting_id=mid))
        self.ok("老闆", "meeting_delete", meeting_id=mid)
        self.fail("老闆", "message_list", meeting_id=mid)
        kept = next(t for t in self.ok("Muse", "task_list")["tasks"] if t["id"] == task)
        self.assertEqual((kept["meeting_id"], kept["meeting_title"]), (None, "測試會議"))
        self.assertIn(closed["decision"]["id"], [d["id"] for d in self.ok("Muse", "decision_list")["decisions"]])

    def test_tasks(self):
        self.fail("老闆", "task_create", title="任務", assignee="路人")
        tid = self.ok("老闆", "task_create", title="任務", assignee="Muse")["id"]
        self.assertIn("blocked_reason", self.fail("Muse", "task_update", task_id=tid, status="blocked"))
        self.assertEqual(self.ok("Muse", "task_update", task_id=tid, status="blocked", blocked_reason="缺資料")["blocked_reason"], "缺資料")
        self.assertIsNone(self.ok("Muse", "task_update", task_id=tid, status="doing")["blocked_reason"])
        self.fail("Muse", "task_update", task_id=tid, status="blocked")
        self.fail("Muse", "task_update", task_id=tid, status="whatever")

    def test_memory_and_decisions(self):
        self.ok("Muse", "memory_write", title="品牌色", content="深綠 100%", tags="設計")
        self.assertEqual(len(self.ok("老闆", "memory_search", query="品牌 100%")["memories"]), 1)
        self.assertEqual(self.ok("老闆", "memory_search", query="100_")["memories"], [])
        did = self.ok("Muse", "decision_create", title="買網域", content="一年一次", needs_boss=True)["id"]
        self.assertIn("只有老闆", self.fail("Muse", "decision_resolve", decision_id=did, result="approved"))
        self.assertEqual(self.ok("老闆", "decision_resolve", decision_id=did, result="approved")["resolved_by"], "老闆")

    def login(self, who):
        status, headers, _ = http(self.base + "/api/login", {"token": self.tokens[who]}, {"X-Office": "1"})
        self.assertEqual(status, 200)
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        return {"Cookie": headers["Set-Cookie"].split(";")[0]}

    def test_web_and_avatar(self):
        self.assertEqual(http(self.base + "/")[0], 200)
        manifest = json.loads(http(self.base + "/manifest.webmanifest")[2])
        for icon in manifest["icons"]:
            self.assertTrue(http(self.base + icon["src"])[2].startswith(b"\x89PNG"))
        self.assertEqual(http(self.base + "/../office.py")[0], 404)
        self.assertEqual(http(self.base + "/api/login", {"token": "x"}, {"X-Office": "1"})[0], 401)
        cookie = self.login("Muse")
        self.assertEqual(http(self.base + "/api/call", {"tool": "office_status"}, cookie)[0], 403)
        self.assertEqual(json.loads(http(self.base + "/api/state", None, cookie)[2])["me"], "Muse")
        web = {**cookie, "X-Office": "1"}
        self.assertEqual(http(self.base + "/api/avatar", b"<svg/>", web)[0], 400)
        self.assertEqual(http(self.base + "/api/avatar", PNG + b"0" * 300 * 1024, web)[0], 400)
        versions = []
        for _ in range(2):
            self.assertEqual(http(self.base + "/api/avatar", PNG, web)[0], 200)
            members = json.loads(http(self.base + "/api/state", None, cookie)[2])["members"]
            versions.append(next(m["avatar_version"] for m in members if m["name"] == "Muse"))
        self.assertLess(versions[0], versions[1])
        status, headers, body = http(self.base + f"/api/avatar/Muse?v={versions[1]}", None, cookie)
        self.assertEqual((status, body), (200, PNG))
        self.assertIn("no-cache", headers["Cache-Control"])
        self.assertEqual(http(self.base + "/api/avatar/Muse", None, {**cookie, "If-None-Match": headers["ETag"]})[0], 304)

    def test_concurrent_posts(self):
        mid = self.ok("老闆", "meeting_create", title="同時發言")["id"]
        threads = [threading.Thread(target=lambda n=n: [self.ok(n, "message_post", meeting_id=mid, content=str(i)) for i in range(10)])
                   for n in NAMES]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(len(self.ok("老闆", "message_list", meeting_id=mid)["messages"]), 40)

    def test_zz_rotate_and_restart(self):
        self.ok("老闆", "memory_write", title="重啟測試", content="還在")
        old, cookie = dict(self.tokens), self.login("Muse")
        self.tokens["Muse"] = secrets.token_urlsafe(40)
        self.write_config(self.tokens)
        self.assertEqual(http(self.base + "/mcp", {}, {"Authorization": f"Bearer {old['Muse']}"})[0], 401)
        self.assertEqual(http(self.base + "/api/state", None, cookie)[0], 401)
        self.assertEqual(self.ok("Muse", "office_status")["you"], "Muse")
        self.stop()
        copy = self.dir / "copy.db"
        copy.write_bytes((self.dir / "office.db").read_bytes())  # 備份就是複製這個檔案
        db = sqlite3.connect(copy)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM memories WHERE title='重啟測試'").fetchone()[0], 1)
        db.close()
        self.start()
        self.assertEqual(len(self.ok("老闆", "memory_search", query="重啟測試")["memories"]), 1)
        logs = (self.dir / "log.txt").read_text(encoding="utf-8")
        for token in [*old.values(), *self.tokens.values()]:
            self.assertNotIn(token, logs)


if __name__ == "__main__":
    unittest.main(verbosity=2)
