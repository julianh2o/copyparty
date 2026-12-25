#!/usr/bin/env python3
# coding: utf-8
from __future__ import division, print_function, unicode_literals

import json
import os
import shutil
import sqlite3
import tempfile
import unittest

from copyparty.__init__ import ANYWIN
from copyparty.authsrv import AuthSrv
from copyparty.httpcli import HttpCli
from copyparty.util import absreal
from tests import util as tu
from tests.util import Cfg


class TestShr(unittest.TestCase):
    def log(self, src, msg, c=0):
        m = "%s" % (msg,)
        if (
            "warning: filesystem-path does not exist:" in m
            or "you are sharing a system directory:" in m
            or "symlink-based deduplication is enabled" in m
            or m.startswith("hint: argument")
        ):
            return

        print(("[%s] %s" % (src, msg)).encode("ascii", "replace").decode("ascii"))

    def assertLD(self, url, auth, els, edl):
        ls = self.ls(url, auth)
        self.assertEqual(ls[0], len(els) == 2)
        if not ls[0]:
            return
        a = [list(sorted(els[0])), list(sorted(els[1]))]
        b = [list(sorted(ls[1])), list(sorted(ls[2]))]
        self.assertEqual(a, b)

        if edl is None:
            edl = els[1]
        can_dl = []
        zs = "f1 f2 f3 f4 l1 l2 l3 l4"
        known_fns = list(sorted(list(set(b[1] + zs.split()))))
        for fn in known_fns:
            if fn == "a.db":
                continue
            furl = url + "/" + fn
            if auth:
                furl += "?pw=p1"
            h, zb = self.curl(furl, True)
            if h.startswith("HTTP/1.1 200 "):
                can_dl.append(fn)
            elif zb.startswith(b">>fb:"):
                can_dl.append(fn)
        self.assertEqual(edl, list(sorted(list(set(can_dl)))))

    def setUp(self):
        self.td = tu.get_ramdisk()
        td = os.path.join(self.td, "vfs")
        os.mkdir(td)
        os.chdir(td)
        os.mkdir("d1")
        os.mkdir("d2")
        os.mkdir("d2/d3")
        os.mkdir("d2/d3/d4")
        for zs in ("d1/f1", "d2/f2", "d2/d3/f3", "d2/d3/d4/f4"):
            with open(zs, "wb") as f:
                f.write(b">>fb:" + zs.encode("utf-8"))
            for dst in ("d1", "d2", "d2/d3", "d2/d3/d4"):
                src, fn = zs.rsplit("/", 1)
                os.symlink(absreal(zs), dst + "/l" + fn[-1:])
        os.symlink(absreal("d2/d3"), absreal("d2/ld"))
        os.symlink(absreal("d2/d3"), absreal("d2/d3/d4/ld"))

        db = sqlite3.connect("a.db")
        with db:
            zs = r"create table sh (k text, pw text, vp text, pr text, st int, un text, t0 int, t1 int)"
            db.execute(zs)
        db.close()

    def tearDown(self):
        os.chdir(tempfile.gettempdir())
        shutil.rmtree(self.td)

    def cinit(self):
        self.asrv = AuthSrv(self.args, self.log)
        self.conn = tu.VHttpConn(self.args, self.asrv, self.log, b"", True)

    def test_drive_share_login(self):
        self.args = Cfg(
            a=["owner:owner-pw"],
            v=["d2:docs:A,owner"],
            shr="/links/",
            shr1="links/",
            shr_db="a.db",
            shr_v=False,
            no_drive=False,
        )
        with sqlite3.connect("a.db") as db:
            db.executemany(
                "insert into sh values (?, ?, 'docs/d3', 'r', 0, 'owner', 1, 0)",
                [("locked", "share-pw"), ("open", "")],
            )
        db.close()
        self.cinit()
        self.addCleanup(self.conn.shutdown)
        self.conn.hsrv.j2["drive"] = tu.J2_ENV.from_string("DRIVE-UI")
        with open(os.path.join(tu.E.mod, "web", "splash.html"), "rb") as f:
            self.conn.hsrv.j2["splash"] = tu.J2_ENV.from_string(
                f.read().decode("utf-8")
            )

        for url in ("links/locked/", "links/locked/d4/"):
            h, body = self.curl(url)
            self.assertIn(h.split()[1], ("401", "403"))
            self.assertIn("unlock this share:", body)
            self.assertIn('name="cppwd"', body)
            self.assertIn('action="/%s"' % url, body)
            self.assertNotIn("cpp_legacy", h)
            self.assertIn(self.curl(url + "?ls")[0].split()[1], ("401", "403"))
        for url in ("links/open/", "links/locked/?pw=share-pw"):
            self.assertEqual(self.curl(url)[1], "DRIVE-UI")
        self.assertIn('"f3"', self.curl("links/locked/?ls&pw=share-pw")[1])

    def test1(self):
        self.args = Cfg(
            a=["u1:p1"],
            v=["::A,u1", "d1:v1:A,u1", "d2/d3:d2/d3:A,u1"],
            shr="/shr/",
            shr1="shr/",
            shr_db="a.db",
            shr_v=False,
        )
        self.cinit()
        L1234 = ["l1", "l2", "l3", "l4"]

        self.assertLD("", True, [["d1", "d2", "v1"], ["a.db"]], [])
        self.assertLD("d1", True, [[], ["f1"] + L1234], None)
        self.assertLD("v1", True, [[], ["f1"] + L1234], None)
        self.assertLD("d2", True, [["d3", "ld"], ["f2"] + L1234], None)
        self.assertLD("d2/d3", True, [["d4"], ["f3"] + L1234], None)
        self.assertLD("d2/d3/d4", True, [["ld"], ["f4"] + L1234], None)
        self.assertLD("d3", True, [], [])

        jt = {
            "k": "r",
            "vp": ["/"],
            "pw": "",
            "exp": "99",
            "perms": ["read", "write"],
        }
        print(self.post_json("?pw=p1&share", jt)[1])
        jt = {
            "k": "d2",
            "vp": ["/d2/"],
            "pw": "",
            "exp": "99",
            "perms": ["read", "write"],
        }
        print(self.post_json("?pw=p1&share", jt)[1])
        jt = {
            "k": "d4",
            "vp": ["/d2/d3/d4/"],
            "pw": "",
            "exp": "99",
            "perms": ["read", "write"],
        }
        print(self.post_json("?pw=p1&share", jt)[1])
        self.conn.shutdown()
        self.cinit()

        self.assertLD("", True, [["d1", "d2", "v1"], ["a.db"]], [])
        self.assertLD("d1", True, [[], ["f1"] + L1234], None)
        self.assertLD("v1", True, [[], ["f1"] + L1234], None)
        self.assertLD("d2", True, [["d3", "ld"], ["f2"] + L1234], None)
        self.assertLD("d2/d3", True, [["d4"], ["f3"] + L1234], None)
        self.assertLD("d2/d3/d4", True, [["ld"], ["f4"] + L1234], None)
        self.assertLD("d3", True, [], [])

        self.assertLD("shr/d2", False, [["ld"], ["f2"] + L1234], None)
        self.assertLD("shr/d2/d3", False, [], None)
        self.assertLD("shr/d2/d3/d4", False, [], None)

        self.assertLD("shr/d4", False, [["ld"], ["f4"] + L1234], None)

        self.assertLD("shr/r", False, [["d1"], ["a.db"]], [])
        self.assertLD("shr/r/d1", False, [[], ["f1"] + L1234], None)
        self.assertLD("shr/r/d2", False, [], None)  # unfortunate
        self.assertLD("shr/r/d2/d3", False, [], None)
        self.assertLD("shr/r/d2/d3/d4", False, [], None)

        self.put("shr/d2/a", 201)
        os.unlink("d2/a")

        self.put("shr/d2/ld/a", 201)
        os.unlink("d2/d3/a")

        self.put("shr/d4/ld/a", 201)
        os.unlink("d2/d3/a")

        self.conn.shutdown()

    def test2(self):
        self.args = Cfg(
            a=["u1:p1"],
            v=["::A,u1", "d1:v1:A,u1", "d2/d3:d2/d3:A,u1"],
            shr="/shr/",
            shr1="shr/",
            shr_db="a.db",
            shr_v=False,
            xvol=True,
        )
        self.cinit()
        L1234 = ["l1", "l2", "l3", "l4"]

        self.assertLD("", True, [["d1", "d2", "v1"], ["a.db"]], [])
        self.assertLD("d1", True, [[], ["f1"] + L1234], None)
        self.assertLD("v1", True, [[], ["f1"] + L1234], None)
        self.assertLD("d2", True, [["d3", "ld"], ["f2"] + L1234], None)
        self.assertLD("d2/d3", True, [["d4"], ["f3"] + L1234], None)
        self.assertLD("d2/d3/d4", True, [["ld"], ["f4"] + L1234], None)
        self.assertLD("d3", True, [], [])

        jt = {
            "k": "r",
            "vp": ["/"],
            "pw": "",
            "exp": "99",
            "perms": ["read", "write"],
        }
        print(self.post_json("?pw=p1&share", jt)[1])
        jt = {
            "k": "d2",
            "vp": ["/d2/"],
            "pw": "",
            "exp": "99",
            "perms": ["read", "write"],
        }
        print(self.post_json("?pw=p1&share", jt)[1])
        jt = {
            "k": "d4",
            "vp": ["/d2/d3/d4/"],
            "pw": "",
            "exp": "99",
            "perms": ["read", "write"],
        }
        print(self.post_json("?pw=p1&share", jt)[1])
        self.conn.shutdown()
        self.cinit()

        self.assertLD("", True, [["d1", "d2", "v1"], ["a.db"]], [])
        self.assertLD("d1", True, [[], ["f1"] + L1234], None)
        self.assertLD("v1", True, [[], ["f1"] + L1234], None)
        self.assertLD("d2", True, [["d3", "ld"], ["f2"] + L1234], None)
        self.assertLD("d2/d3", True, [["d4"], ["f3"] + L1234], None)
        self.assertLD("d2/d3/d4", True, [["ld"], ["f4"] + L1234], None)
        self.assertLD("d3", True, [], [])

        self.assertLD("shr/d2", False, [["ld"], ["f2"] + L1234], ["f2", "l2"])
        self.assertLD("shr/d2/d3", False, [], [])
        self.assertLD("shr/d2/d3/d4", False, [], None)

        self.assertLD("shr/d4", False, [["ld"], ["f4"] + L1234], ["f4", "l4"])

        self.assertLD("shr/r", False, [["d1"], ["a.db"]], [])
        self.assertLD("shr/r/d1", False, [[], ["f1"] + L1234], ["f1", "l1", "l2"])
        self.assertLD("shr/r/d2", False, [], [])  # unfortunate
        self.assertLD("shr/r/d2/d3", False, [], [])
        self.assertLD("shr/r/d2/d3/d4", False, [], None)

        self.put("shr/d2/a", 201)
        os.unlink("d2/a")

        self.put("shr/d2/ld/a", 401)
        self.put("shr/d4/ld/a", 401)

        self.conn.shutdown()

    def test_drive_share_controls(self):
        self.args = Cfg(
            a=["owner:owner-pw", "other:other-pw"],
            v=[
                "d2:docs:r:r,other:A,owner:.,owner",
                "d1:docs/nested:r:A,owner:c,shr_who=no",
                "d5:admin-only:r:r,other:A,owner:c,shr_who=a",
            ],
            shr="/links/",
            shr1="links/",
            shr_db="a.db",
            shr_v=False,
        )
        logs = []
        self.log = lambda src, msg, c=0: logs.append(msg)
        os.mkdir("d5")
        os.mkdir("d2/d3/.hidden")
        db = sqlite3.connect("a.db")
        with db:
            db.execute("create table sf (k text, vp text)")
            db.executemany(
                "insert into sh values (?, ?, ?, 'r', 0, ?, 1, ?)",
                [
                    ("owner-root", "", "docs", "owner", 0),
                    ("owner-locked", "share-pw", "docs/d3", "owner", 0),
                    ("owner-expired", "", "docs/d3", "owner", 1),
                    ("other-link", "", "docs/d3", "other", 0),
                ],
            )
        db.close()
        self.cinit()
        self.addCleanup(self.conn.shutdown)

        def listing(path, password="", more="&drive_shares"):
            h, b = self.curl(path + "?ls" + more + ("&pw=" + password if password else ""))
            self.assertEqual(h.split()[1], "200")
            for secret in ("owner-root", "owner-locked", "owner-expired", "other-link", "share-pw"):
                self.assertNotIn(secret, b)
            return json.loads(b)

        def dirs(ls):
            return {x["href"].rstrip("/"): x for x in ls["dirs"]}

        home = dirs(listing("", "owner-pw"))
        self.assertEqual(home["docs"]["share_modes"], ["link-only"])
        self.assertTrue(home["admin-only"]["can_share"])
        self.assertNotIn("can_share", dirs(listing("", "other-pw"))["admin-only"])
        own = listing("docs/", "owner-pw")
        self.assertTrue(own["can_share"])
        self.assertTrue(dirs(own)["d3"]["can_share"])
        self.assertEqual(dirs(own)["d3"]["share_modes"], ["inherited link-only", "password"])
        self.assertEqual(dirs(listing("docs/", "other-pw"))["d3"]["share_modes"], ["link-only"])

        sub = dirs(listing("docs/d3/", "owner-pw", "&drive_shares&dots"))
        self.assertEqual(sub["d4"]["share_modes"], ["inherited link-only", "inherited password"])
        self.assertNotIn("share_modes", sub[".hidden"])
        self.assertNotIn("share_modes", dirs(own)["nested"])
        self.assertNotIn("can_share", dirs(own)["nested"])
        for ls in (
            listing("docs/"),
            listing("docs/", "owner-pw", ""),
            listing("docs/", "share-pw"),
            listing("links/owner-root/", "owner-pw"),
        ):
            self.assertNotIn("can_share", ls)
            for row in ls["dirs"]:
                self.assertNotIn("can_share", row)
                self.assertNotIn("share_modes", row)

        req = {"k": "new", "vp": ["/docs/nested/"], "pw": "", "exp": "10080", "perms": ["read"]}
        self.assertEqual(self.post_json("?share&pw=owner-pw", req)[0].split()[1], "400")
        req.update(k="new-file-link", vp=["/docs/f2"], pw="owner-pw")
        self.assertEqual(self.post_json("?share&pw=owner-pw", req)[0].split()[1], "400")
        req["pw"] = "new-file-pw"
        logs[:] = []
        h, b = self.post_json("?share&pw=owner-pw", req)
        self.assertEqual(h.split()[1], "201", "\n".join(logs))
        self.assertTrue(b.strip().endswith("/links/new-file-link/f2"))
        self.assertNotIn("new-file-pw", "\n".join(logs))
        self.assertNotIn("new-file-link", "\n".join(logs))

    def ls(self, url: str, auth: bool):
        zs = url + "?ls" + ("&pw=p1" if auth else "")
        h, b = self.curl(zs)
        if not h.startswith("HTTP/1.1 200 "):
            return (False, [], [])
        jo = json.loads(b)
        return (
            True,
            [x["href"].rstrip("/") for x in jo.get("dirs") or {}],
            [x["href"] for x in jo.get("files") or {}],
        )

    def curl(self, url: str, binary=False):
        h = "GET /%s HTTP/1.1\r\nConnection: close\r\n\r\n"
        HttpCli(self.conn.setbuf((h % (url,)).encode("utf-8"))).run()
        if binary:
            h, b = self.conn.s._reply.split(b"\r\n\r\n", 1)
            return [h.decode("utf-8"), b]

        return self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)

    def post_json(self, url: str, data):
        buf = json.dumps(data).encode("utf-8")
        msg = [
            "POST /%s HTTP/1.1" % (url,),
            "Connection: close",
            "Content-Type: application/json",
            "Content-Length: %d" % (len(buf),),
            "\r\n",
        ]
        buf = "\r\n".join(msg).encode("utf-8") + buf
        print("PUT -->", buf)
        HttpCli(self.conn.setbuf(buf)).run()
        return self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)

    def put(self, url: str, expect: str):
        h = "PUT /%s HTTP/1.1\r\nContent-Length: 1\r\n\r\n`"
        HttpCli(self.conn.setbuf((h % (url,)).encode("utf-8"))).run()
        h, r = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        self.assertEqual(expect, int(h.split(" ")[1]))
