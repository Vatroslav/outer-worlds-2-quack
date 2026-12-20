"""The rifts you can open (Vatra, 2026-12-20: all of them on the map, found or not, to mark solved or
to put a note on). Read-only; what you mark is kept by markers.py.

- A rift is an actor of the blueprint class RIFT in a region's level or its world partition cells
  (none of them sits in a data layer: checked 2026-12-20 on every .umap of patch 2.1.0). Its
  identity is the ObsidianIDComponent GUID, as in the save, so a mark stays with its rift.
- Checked 2026-12-20 on Vatra's screenshot of the game's map: the three rifts of that floor fall on
  its three rift icons within 2 px, and the position from the save of that minute on the arrow.
- Shown: the rifts of every region the newest save has a level state for (the places you've been),
  without the ones the save marks hidden or destroyed (worlditems.hidden, destroyed). Subclasses of
  RIFT count only when the save has a record of the actor, so nothing is drawn that the world
  doesn't have yet. Rifts that are a part of another actor have no position of their own and are
  left out.
- The scan reads every .umap once per game build (25 s; cache/rifts-<hash>.pkl) and runs in the
  background, like the look at each new save.
- Whether a rift is solved isn't read from the save: you mark it.

Usage:
  python rifts.py    # number of rifts per region you've been in
"""

import hashlib
import pickle
import re
import threading
from pathlib import Path

import game
import save as ts
import worlditems

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache"
RIFT = "/Game/Blueprints/World/Interactable/Rifts/BP_Rift"
ICON = "/Game/UI/General/Icons/Minimap/T_UI_Icon_Minimap_Rift"
LEVEL = re.compile(r"/([^/]+)_P(?:\.umap|/_Generated_/[^/]+\.umap)$", re.I)


def _scan():
    s = game.store()
    out = {}
    for key, ref in s.files.items():
        m = LEVEL.search(key)
        if not m:
            continue
        raw = s.read_chunk(ref)
        if b"BP_Rift" not in raw:
            continue
        p = worlditems._Pkg(raw)
        for i, e in enumerate(p.z.exports):
            c = p.cls(e["class"]) or ""
            if not re.match(re.escape(RIFT) + r"(_|$)", c) or p.actor(i) != i:
                continue
            pos, guid = p.place(i)
            if pos is not None and guid is not None:
                out.setdefault(m.group(1).lower(), []).append({"id": guid.hex(), "pos": pos, "plain": c == RIFT})
    return out


def static():
    """{region code, lowercase: [{id, pos (cm), plain}]} for the whole game, cached per game build and
    this file."""
    h = hashlib.sha1(game.game_version().encode() + Path(__file__).read_bytes()).hexdigest()[:16]
    f = CACHE / f"rifts-{h}.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    res = _scan()
    for old in CACHE.glob("rifts-*.pkl"):
        old.unlink()
    tmp = f.with_suffix(".tmp")
    tmp.write_bytes(pickle.dumps(res))
    tmp.replace(f)
    return res


def present(d):
    """{region code: [{id, pos}]} of the rifts in the world in save d, in the regions you've been in."""
    all_rifts = static()
    out = {}
    for name in ts.entries(d):
        code, sep, _hash = name.partition("_P_")
        mine = all_rifts.get(code.lower()) if sep else None
        if not mine or code in out:
            continue
        lvl = worlditems._level(d, code)
        off = worlditems.hidden(lvl) | worlditems.destroyed(lvl)
        seen = {m.group(1) for m in worlditems.RECORD.finditer(lvl)}
        here = [{"id": r["id"], "pos": r["pos"]} for r in mine
                if (g := bytes.fromhex(r["id"])) not in off and (r["plain"] or g in seen)]
        if here:
            out[code] = here
    return out


def icon():
    """URL of the game's own map icon of a rift (cache/assets/ui/rift.png, extracted once), or None."""
    f = CACHE / "assets" / "ui" / "rift.png"
    if not f.exists():
        img = game.texture(ICON)
        if img is None:
            return None
        f.parent.mkdir(parents=True, exist_ok=True)
        img.save(f)
    return "ui/rift.png"


# --- background state for the page ----------------------------------------------------------

_lock = threading.Lock()
_state = {"key": None, "regions": {}, "error": None, "busy": False}


def current():
    """{regions: present(newest save), error}; worked out in the background, until then the previous
    save's rifts."""
    save = ts.latest_save()
    key = (str(save), save.stat().st_mtime) if save else None
    with _lock:
        out = {k: _state[k] for k in ("regions", "error")}
        if key is None or _state["key"] == key or _state["busy"]:
            return out
        _state["busy"] = True

    def work():
        res = {"key": key, "regions": out["regions"], "error": None}
        try:
            res["regions"] = present(ts.load(save))
        except Exception as e:
            res["error"] = f"{type(e).__name__}: {e}"
        with _lock:
            _state.update(res, busy=False)

    threading.Thread(target=work, daemon=True).start()
    return out


if __name__ == "__main__":
    print({c: len(r) for c, r in present(ts.load(ts.latest_save())).items()}, icon())
