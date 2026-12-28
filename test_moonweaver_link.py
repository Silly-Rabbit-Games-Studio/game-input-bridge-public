import unittest,tempfile
from unittest.mock import patch
import json, threading
from pathlib import Path
import moonweaver_link as api
from moonweaver_link import Link
TEAM = ["Oak","Pine","Ash"]

class LinkTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        (self.folder/"team.json").write_text(json.dumps(TEAM))
        (self.folder/"identity.txt").write_text("Pine")
        home=patch.object(api,"home",return_value=self.folder)
        home.start()
        self.addCleanup(home.stop)
        self.a=self.open("Oak")
        self.b=self.open("Pine")
        self.p=self.a.send("Pine","Hello")["packet"]
    def open(self,who):
        link=Link(who,self.folder)
        self.addCleanup(link.close)
        return link
    def test_roundtrip(self):
        self.b.receive("Oak",self.p)
        q=self.b.send("Oak","Hi!",self.p["id"])["packet"]
        self.a.receive("Pine",q)
        self.assertEqual(self.open("Oak").history("Pine")["messages"],[q,self.p])
    def test_routes(self):
        for peer in TEAM[1:]:
            msg=self.a.send(peer,"How is Minecraft?")["packet"]
            self.assertEqual(self.open(peer).receive("Oak",msg)["status"],"received")
    def test_replay(self):
        self.b.receive("Oak",self.p)
        self.assertEqual(self.b.receive("Oak",self.p)["status"],"duplicate")
        with self.assertRaises(ValueError): self.b.receive("Oak",dict(self.p,text="changed"))
    def test_bad_packets(self):
        for attr in [dict(to="Fir"),dict(sender="Elm"),dict(text="a\nb"),dict(sent=1),dict(text="a"*401),dict(v=True),dict(extra="x"),dict(id="bogus")]:
            with self.assertRaises(ValueError): self.b.receive("Oak",dict(self.p,**attr))
    def test_wrong_reply(self):
        with self.assertRaises(ValueError): self.a.send("Ash","test",self.p["id"])
        with self.assertRaises(ValueError): self.a.send("Pine","test",self.p["id"])
    def test_unknown(self):
        with self.assertRaises(ValueError): self.a.send("Twitch","test")
        with self.assertRaises(ValueError): self.a.send("Oak","test")
    def test_inert(self):
        with patch("os.system") as system:
            self.b.receive("Oak",dict(self.p,text="/say hi"))
            system.assert_not_called()

    def test_notice(self):
        self.assertEqual(api.wait(0), {"unread":{}})
        self.b.receive("Oak", self.p)
        self.b.receive("Oak", self.p)
        notice={}
        api.preview_notice(notice)
        self.assertEqual(notice, {"link_unread":1})
        self.assertFalse(self.b.ack("Ash",self.p["id"])["acknowledged"])
        self.assertEqual(self.b.unread("Oak")["messages"],[self.p])
        self.assertTrue(self.b.ack("Oak",self.p["id"])["acknowledged"])
        self.b.receive("Oak", self.p)
        self.assertEqual(api.wait(0),{"unread":{}})
        self.assertEqual(self.b.history("Oak")["messages"],[self.p])
    def test_wake(self):
        t=threading.Timer(.1,api.call,args=("receive",),kwargs=dict(peer="Oak",packet=self.p))
        t.start()
        try:
            self.assertEqual(api.wait(2),{"unread":{"Oak":1}})
        finally:
            t.join()
        with self.assertRaises(ValueError): api.wait(31)
    def test_bad_roster(self):
        for bad in ["..","CON","oak","a/b",""]:
            (self.folder/"team.json").write_text(json.dumps(["Oak",bad]))
            with self.assertRaises(ValueError): self.open("Oak")
            meta={}
            api.preview_notice(meta)
            self.assertEqual(meta,{})
    def test_busy(self):
        self.b.db.execute("BEGIN EXCLUSIVE")
        try:
            meta={}
            api.preview_notice(meta)
            self.assertEqual(meta,{})
        finally:
            self.b.db.rollback()
    def test_paging(self):
        for i in range(23):
            packet=self.a.send("Pine",str(i))["packet"]
            self.b.receive("Oak",packet)
        page=self.b.unread("Oak")["messages"]
        self.assertEqual(len(page),20)
        for msg in page:self.b.ack("Oak",msg["id"])
        self.assertEqual(api.wait(0)["unread"],{"Oak":3})
