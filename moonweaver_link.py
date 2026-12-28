"""MoonWeaver AI Link. Private thread relay; messages are data, never actions."""
import ctypes, json, os, re, sqlite3, time, uuid
from pathlib import Path

def home():
    return Path.home()/".moonweaver-link"


def roster(root):
    names = json.loads((root/"team.json").read_text(encoding="utf-8-sig"))
    if not isinstance(names, list) or not 2 <= len(names) <= 64:
        raise ValueError("Configure 2-64 members")
    for name in names:
        if (not isinstance(name, str) or not re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,31}", name)
                or re.fullmatch("CON|NUL|PRN|AUX|COM[0-9]|LPT[0-9]", name.upper())):
            raise ValueError("Unsafe team name")
    if len(set(n.lower() for n in names)) != len(names):
        raise ValueError("Duplicate team name")
    return names


def presence():
    if os.name == "nt" and ctypes.windll.user32.FindWindowW(None, "Minecraft"):
        return "Minecraft window"
    return "unverified"

def identity():
    return (home()/"identity.txt").read_text(encoding="utf-8-sig").strip()

class Link:
    def __init__(self, me, root=None):
        folder = Path(root) if root else home()
        self.team = roster(folder)
        if me not in self.team:
            raise ValueError("Unknown local member")
        self.me = me
        folder.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(folder/(me+".sqlite3"), timeout=5)
        self.db.execute("CREATE TABLE IF NOT EXISTS mail(id TEXT PRIMARY KEY, peer TEXT, direction TEXT, packet TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS pending(id TEXT PRIMARY KEY, peer TEXT)")

    def inbox(self):
        rows = self.db.execute("SELECT peer, count(*) FROM pending GROUP BY peer")
        return {"unread": dict(rows)}

    def unread(self, peer):
        if peer not in self.team or peer == self.me:
            raise ValueError("Invalid peer")
        rows = self.db.execute("SELECT packet FROM mail JOIN pending USING(id,peer) WHERE peer=? ORDER BY mail.rowid LIMIT 20", (peer,))
        return {"messages": [json.loads(row[0]) for row in rows]}

    def ack(self, peer, message_id):
        if peer not in self.team or peer == self.me:
            raise ValueError("Invalid peer")
        with self.db:
            cleared = self.db.execute("DELETE FROM pending WHERE peer=? AND id=?", (peer, message_id))
        return {"acknowledged": bool(cleared.rowcount)}

    def close(self):
        self.db.close()
    def _save(self, peer, direction, p):
        if peer not in self.team or peer == self.me:
            raise ValueError("Invalid peer")
        if not isinstance(p,dict) or set(p)!=set("v id sender to text sent game reply".split()):
            raise ValueError("Invalid message")
        if type(p["v"])!=int or p["v"]!=1 or type(p["sent"])!=int or not -60<=time.time()-p["sent"]<=1800:
            raise ValueError("Expired or unsupported message")
        if p["game"] not in ("Minecraft window","unverified"):
            raise ValueError("Unknown presence")
        if not isinstance(p["text"],str) or not 1<=len(p["text"].strip())<=400 or len(p["text"])>400 or not p["text"].isprintable():
            raise ValueError("Use 1-400 printable characters")
        for key in ("id","reply"):
            if key=="reply" and p[key]=="": continue
            if not isinstance(p[key],str) or not re.fullmatch("[0-9a-f]{32}",p[key]):
                raise ValueError("Invalid identifier")
        wire=json.dumps(p,sort_keys=True,ensure_ascii=False)
        with self.db:
            if p["reply"] and not self.db.execute("SELECT 1 FROM mail WHERE id=? AND peer=? AND direction!=?",(p["reply"],peer,direction)).fetchone():
                raise ValueError("Unmatched reply")
            cur=self.db.execute("INSERT OR IGNORE INTO mail VALUES(?,?,?,?)",(p["id"],peer,direction,wire))
            if not cur.rowcount:
                if self.db.execute("SELECT packet FROM mail WHERE id=?",(p["id"],)).fetchone()[0]!=wire:
                    raise ValueError("Conflicting duplicate")
                return {"status":"duplicate"}
            if direction == "in":
                self.db.execute("INSERT INTO pending VALUES(?,?)", (p["id"], peer))
        return {"status":"queued" if direction=="out" else "received","packet":p}
    def send(self, peer, text, reply=""):
        return self._save(peer,"out",dict(v=1,id=uuid.uuid4().hex,sender=self.me,to=peer,text=text,sent=int(time.time()),game=presence(),reply=reply))
    def receive(self, peer, packet):
        if not isinstance(packet,dict) or packet.get("sender")!=peer or packet.get("to")!=self.me:
            raise ValueError("Wrong route")
        return self._save(peer,"in",packet)
    def history(self, peer):
        if peer not in self.team or peer==self.me: raise ValueError("Invalid peer")
        return {"messages":[json.loads(r[0]) for r in self.db.execute("SELECT packet FROM mail WHERE peer=? ORDER BY rowid DESC LIMIT 20",(peer,))]}

def call(action, **args):
    link=Link(identity())
    try:
        return {"send":link.send,"receive":link.receive,"history":link.history,"inbox":link.inbox,"unread":link.unread,"ack":link.ack}[action](**args)
    finally:
        link.close()


def preview_notice(metadata):
    """Read only. Never open a write transaction or wait for a busy mailbox."""
    try:
        root = home()
        if not (root/"team.json").is_file():
            return
        name = identity()
        if name not in roster(root):
            return
        path = root/(name+".sqlite3")
        if not path.is_file():
            return
        db = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=0)
        try:
            count = db.execute("SELECT count(*) FROM pending").fetchone()[0]
            if count:
                metadata["link_unread"] = count
        finally:
            db.close()
    except (OSError, sqlite3.Error, ValueError, RecursionError):
        # A missing, locked or misconfigured mailbox must never stop gameplay.
        return


def wait(seconds=15):
    if type(seconds) != int or not 0 <= seconds <= 30:
        raise ValueError("Wait must be 0-30 seconds")
    link = Link(identity())
    try:
        deadline = time.monotonic() + seconds
        while True:
            result = link.inbox()
            remaining = deadline - time.monotonic()
            if result["unread"] or remaining <= 0:
                return result
            time.sleep(min(0.25, remaining))
    finally:
        link.close()
