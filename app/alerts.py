"""Price alerts: a wishlist game that drops to the price you set. Uses only the prices Masterlog already checks for Deals
(Steam in your region, CheapShark's PC stores, PlayStation, Microsoft, Nintendo eShop, eBay), so nothing new is asked of
any store. Every price is turned into GEL with the day's rate (deals.py) just to compare them; what you're told is the
store's own price."""
import re
import time

REARM = 7 * 24 * 3600   # once you've been told, the same alert speaks again only if the price drops further or a week passes


def _num(text):
    t = re.sub(r"[^\d.,]", "", str(text or ""))
    if not t:
        return None
    dec = "," if t.rfind(",") > t.rfind(".") and len(t) - t.rfind(",") <= 3 else "."
    try:
        return float(t.replace(".", "").replace(",", ".") if dec == "," else t.replace(",", ""))
    except ValueError:
        return None


def offers(entry, ps_cur="USD"):
    """Every (store, price, currency) Deals knows for one game."""
    e, out = entry or {}, []
    if e.get("steam"):
        out.append(("Steam", e["steam"].get("final"), e["steam"].get("currency") or "USD"))
    for d in (e.get("stores") or {}).get("deals") or []:
        if d.get("store") == "Steam" and e.get("steam"):
            continue
        out.append((d.get("store") or "PC store", d.get("price"), "USD"))
    if (e.get("eshop") or {}).get("initial"):
        out.append(("Nintendo eShop", e["eshop"].get("final"), e["eshop"].get("currency") or "EUR"))
    if (e.get("ps") or {}).get("final"):
        f = 0.0 if re.search(r"free", str(e["ps"]["final"]), re.I) else _num(e["ps"]["final"])
        out.append(("PlayStation Store", f, ps_cur))
    if (e.get("xbox") or {}).get("initial"):
        out.append(("Microsoft Store", e["xbox"].get("final"), e["xbox"].get("currency") or "USD"))
    if (e.get("ebay") or {}).get("price"):
        out.append(("eBay", (e["ebay"]["price"] or 0) + (e["ebay"].get("shipping") or 0), e["ebay"].get("currency") or "USD"))
    return [o for o in out if isinstance(o[1], (int, float))]


def in_gel(amount, cur, rates):
    if amount is None:
        return None
    if cur == "GEL":
        return amount
    r = (rates or {}).get(cur)
    return amount * r if r else amount * 2.7 if cur == "USD" else None


def best(entry, rates, ps_cur="USD"):
    scored = [(in_gel(p, c, rates), s, p, c) for s, p, c in offers(entry, ps_cur)]
    scored = [x for x in scored if x[0] is not None]
    return min(scored) if scored else None


def check(alerts, games, rates, ps_cur="USD", now=None):
    """alerts: {name: {"price", "cur", "said"?: {"gel", "t"}}}. Returns (hits, alerts_updated): a hit is
    {"name", "store", "price", "cur", "target", "new"}; "new" means it's the first time at this price (worth a notification)."""
    now = now or time.time()
    hits, out = [], {}
    for name, a in (alerts or {}).items():
        a = dict(a or {})
        out[name] = a
        try:
            target = float(a.get("price"))
        except (TypeError, ValueError):
            continue
        b = best((games or {}).get(name), rates, ps_cur)
        tg = in_gel(target, a.get("cur") or "USD", rates)
        if not b or tg is None or b[0] > tg + 0.005:
            continue
        said = a.get("said") or {}
        new = not said or b[0] < (said.get("gel") or 9e9) - 0.01 or now - (said.get("t") or 0) > REARM
        if new:
            a["said"] = {"gel": round(b[0], 2), "t": now}
        hits.append({"name": name, "store": b[1], "price": b[2], "cur": b[3], "target": target, "target_cur": a.get("cur") or "USD", "new": new})
    return hits, out
