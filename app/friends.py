"""Friends from Steam and PlayStation, read-only: who they are, who's online and what they're playing, and which of
your games they have. Uses the sign-ins you already linked under Accounts (your Steam Web API key, your PSN sign-in),
so nothing new is asked for. Nothing is ever sent to a friend or posted anywhere.

Steam lists the games a friend owns when their game details are public. PlayStation has no "owned games" for other
people, so for PSN friends it's the games they have trophies in (played), and the page says so."""
import json
import os
import re
import threading
import time
import urllib.parse

from accounts import Steam, _http

PRESENCE_EVERY = 10 * 60      # who's online: at most every ten minutes
GAMES_EVERY = 24 * 3600       # friends' games: once a day
GAMES_CAP = 60                # friends whose games are read each day, most recently online first

STEAM_STATE = {0: "offline", 1: "online", 2: "busy", 3: "away", 4: "away", 5: "online", 6: "online"}


def key(name):
    """The same loose name key the page uses to match games (case, punctuation and ™/® don't matter)."""
    return re.sub(r"[^a-z0-9]+", "", re.sub(r"[™®©]", "", str(name or "")).lower())


def steam_friends(api_key, sid):
    k = urllib.parse.quote(api_key)
    out = _http(f"{Steam.API}/ISteamUser/GetFriendList/v1/?key={k}&steamid={sid}&relationship=friend")
    ids = [f["steamid"] for f in (out.get("friendslist") or {}).get("friends") or [] if f.get("steamid")]
    people = []
    for i in range(0, len(ids), 100):
        r = _http(f"{Steam.API}/ISteamUser/GetPlayerSummaries/v2/?key={k}&steamids={','.join(ids[i:i + 100])}")
        for p in (r.get("response") or {}).get("players") or []:
            st = STEAM_STATE.get(p.get("personastate", 0), "online")
            people.append({"id": "steam:" + p["steamid"], "sid": p["steamid"], "src": "steam", "name": p.get("personaname") or p["steamid"],
                           "avatar": p.get("avatarmedium") or p.get("avatar"), "url": p.get("profileurl"),
                           "state": "playing" if p.get("gameextrainfo") else st, "game": p.get("gameextrainfo") or "",
                           "seen": p.get("lastlogoff") or 0, "public": p.get("communityvisibilitystate") == 3})
    return people


def steam_games(api_key, sid):
    out = _http(f"{Steam.API}/IPlayerService/GetOwnedGames/v1/?key={urllib.parse.quote(api_key)}&steamid={sid}&include_appinfo=1&format=json")
    return [g.get("name") for g in (out.get("response") or {}).get("games") or [] if g.get("name")]


PSN_API = "https://m.np.playstation.com/api/userProfile/v1/internal/users"


def psn_friends(access):
    h = {"Authorization": f"Bearer {access}"}
    ids = (_http(f"{PSN_API}/me/friends?limit=1000", headers=h).get("friends") or [])
    people = []
    for i in range(0, len(ids), 100):
        chunk = ids[i:i + 100]
        profs = _http(f"{PSN_API}/profiles?accountIds={','.join(chunk)}", headers=h).get("profiles") or []
        try:
            pres = _http(f"{PSN_API}/basicPresences?type=primary&accountIds={','.join(chunk)}", headers=h).get("basicPresences") or []
        except Exception:
            pres = []
        pres = {p.get("accountId"): p for p in pres}
        for aid, p in zip(chunk, profs):
            pr = pres.get(aid) or {}
            info = pr.get("primaryPlatformInfo") or {}
            game = ((pr.get("gameTitleInfoList") or [{}])[0]).get("titleName") or ""
            online = info.get("onlineStatus") == "online" or pr.get("availability") == "availableToPlay"
            avs = sorted(p.get("avatars") or [], key=lambda a: {"s": 0, "m": 1, "l": 2, "xl": 3}.get(a.get("size"), 1))
            people.append({"id": "psn:" + aid, "aid": aid, "src": "psn", "name": p.get("onlineId") or aid,
                           "avatar": (avs[min(1, len(avs) - 1)].get("url") if avs else None), "platform": info.get("platform") or "",
                           "url": f"https://profile.playstation.com/{urllib.parse.quote(p.get('onlineId') or '')}" if p.get("onlineId") else None,
                           "state": "playing" if online and game else "online" if online else "offline", "game": game if online else "",
                           "seen": 0, "public": True})
    return people


def psn_games(access, aid):
    page = _http(f"https://m.np.playstation.com/api/trophy/v1/users/{aid}/trophyTitles?limit=800", headers={"Authorization": f"Bearer {access}"})
    return [re.sub(r"\s*(Trophies|Trophy Set)$", "", t.get("trophyTitleName") or "", flags=re.I).strip()
            for t in page.get("trophyTitles") or [] if t.get("trophyTitleName")]


class Friends:
    def __init__(self, data_dir):
        self.path = os.path.join(data_dir, "friends.json")
        self.lock = threading.Lock()
        self.busy = False
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
        except Exception:
            self.data = {}
        for s in ("steam", "psn"):
            self.data.setdefault(s, {"list": [], "t": 0, "error": None})
        self.data.setdefault("games", {})     # friend id -> {"names": [...], "t": time}

    def _write(self):
        tmp = self.path + ".tmp"
        with self.lock, open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f)
        os.replace(tmp, self.path)

    def stale(self, now=None):
        now = now or time.time()
        return any(now - (self.data[s].get("t") or 0) > PRESENCE_EVERY for s in ("steam", "psn"))

    def refresh(self, steam=None, psn_access=None, now=None):
        """steam: {"key", "sid"} or None; psn_access: a callable giving a bearer token, or None. Errors are kept per
        source so one service being down doesn't hide the other."""
        now = now or time.time()
        if self.busy:
            return
        self.busy = True
        try:
            jobs = []
            if steam and steam.get("key") and steam.get("sid"):
                jobs.append(("steam", lambda: steam_friends(steam["key"], steam["sid"])))
            else:
                self.data["steam"] = {"list": [], "t": now, "error": None, "off": True}
            access = None
            if psn_access:
                try:
                    access = psn_access()
                except Exception as e:
                    self.data["psn"].update(t=now, error=str(e))
            if access:
                jobs.append(("psn", lambda: psn_friends(access)))
            elif not psn_access:
                self.data["psn"] = {"list": [], "t": now, "error": None, "off": True}
            for src, fn in jobs:
                try:
                    self.data[src] = {"list": fn(), "t": now, "error": None}
                except Exception as e:
                    msg = str(e) or e.__class__.__name__
                    if "401" in msg and src == "steam":
                        msg = "Steam says your friends list is private. Set Profile → Privacy → Friends list to Public."
                    self.data[src].update(t=now, error=msg)
            self._games(steam, access, now)
            self._write()
        finally:
            self.busy = False

    def _games(self, steam, access, now):
        people = sorted(self.data["steam"]["list"] + self.data["psn"]["list"],
                        key=lambda p: (p["state"] == "offline", -(p.get("seen") or 0)))
        done = 0
        for p in people:
            if done >= GAMES_CAP:
                break
            had = self.data["games"].get(p["id"]) or {}
            if now - (had.get("t") or 0) < GAMES_EVERY:
                continue
            try:
                if p["src"] == "steam" and steam:
                    names = steam_games(steam["key"], p["sid"])
                elif p["src"] == "psn" and access:
                    names = psn_games(access, p["aid"])
                else:
                    continue
                self.data["games"][p["id"]] = {"names": names, "t": now}
            except Exception:
                self.data["games"][p["id"]] = {"names": had.get("names") or [], "t": now, "hidden": True}
            done += 1
            time.sleep(0.25)
        alive = {p["id"] for p in people}
        for fid in [f for f in self.data["games"] if f not in alive]:
            self.data["games"].pop(fid)

    def view(self, my_games=()):
        """What the page shows: everyone, online first, and for each of your games (by name) who has it."""
        people = self.data["steam"]["list"] + self.data["psn"]["list"]
        order = {"playing": 0, "online": 1, "busy": 2, "away": 3, "offline": 4}
        people = sorted((dict(p) for p in people), key=lambda p: (order.get(p["state"], 4), p["name"].lower()))
        mine = {key(n): n for n in my_games or ()}
        owners = {}
        names = {p["id"]: p for p in people}
        for fid, g in self.data["games"].items():
            p = names.get(fid)
            if not p:
                continue
            for n in g.get("names") or []:
                k = key(n)
                if k in mine:
                    owners.setdefault(mine[k], []).append({"name": p["name"], "src": p["src"], "how": "owns" if p["src"] == "steam" else "played"})
        for p in people:
            g = self.data["games"].get(p["id"]) or {}
            p["games"] = len(g.get("names") or []) if not g.get("hidden") else None
        return {"list": people, "owners": owners,
                "sources": {s: {"t": self.data[s].get("t"), "error": self.data[s].get("error"), "off": self.data[s].get("off", False),
                                "count": len(self.data[s]["list"])} for s in ("steam", "psn")}}
