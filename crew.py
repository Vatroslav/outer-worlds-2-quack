"""How well your companions know each other, from the newest save (the Crew view).

- The game keeps a number for some pairs of companions in global variables named `...Rapport`. Only
  four of the 15 pairs have one (every companion conversation in the install searched 2026-12-11 and
  again 2026-12-18 after patch 2.1.0.1); the conversations between the other pairs count nothing.
- `GlobalVars.dat`: `[u32 count]` at 24, then `[16 bytes id][i32 value]` per variable, only for the
  variables set so far: a pair that isn't there yet is 0. Checked 2026-12-18 on 584 saves.
- `CompanionManager.dat` from byte 25: four lists `[u32 n][n x u8 id]`: recruited, one that was empty on
  every save looked at (meaning unknown), the companions walking with you (empty on the ship), the party
  (also on the ship).
- Milestones: the numbers the companion conversations compare a pair's value with
  (`IsGlobalValue <id> "GreaterThanOrEquals" <n>`), read from the install once per run. Conversations
  elsewhere in the game compare with the same numbers (2026-12-18). What happens at a milestone is
  story, so it's neither read nor shown.

Usage:
  python crew.py            # pairs of the newest save
  python crew.py --check    # every save backup, where a value or the party changed (minutes)
"""

import functools
import re
import struct
import sys
from pathlib import Path

import save as ts

COMPANIONS = {7: "Niles", 8: "Valerie", 9: "Aza", 10: "Marisol", 11: "Tristan", 12: "Inez"}
# pair -> id of its variable as the save stores it
PAIRS = {
    (7, 12): "f7d17798944e53dae3a7d094f8816a69",
    (12, 10): "141f82bd9640263bc2a475918b06e283",
    (7, 11): "90f1eb986149668f9f1b61b6ca9f33cb",
    (11, 12): "25576f3a134c2cbba57378aee5b4e628",
}


def global_values(d):
    """{16-byte id: value} of the global variables in a save (save.load)."""
    start, size = ts.entries(d)["GlobalVars.dat"]
    (n,) = struct.unpack_from("<I", d, start + 24)
    if 28 + 20 * n > size:
        raise ValueError(f"GlobalVars.dat: {n} variables in {size} bytes")
    at = range(start + 28, start + 28 + 20 * n, 20)
    return {d[i : i + 16]: struct.unpack_from("<i", d, i + 16)[0] for i in at}


def party(d):
    """Ids of the companions in the party."""
    start, size = ts.entries(d)["CompanionManager.dat"]
    q, lists = start + 25, []
    for _ in range(4):
        (n,) = struct.unpack_from("<I", d, q)
        if q + 4 + n > start + size:
            raise ValueError(f"CompanionManager.dat: list of {n} in {size} bytes")
        lists.append(list(d[q + 4 : q + 4 + n]))
        q += 4 + n
    return lists[3]


@functools.lru_cache(maxsize=1)
def milestones():
    """{pair: sorted numbers the companion conversations compare its value with}."""
    import game

    text_id = {p: "%08x%08x%08x%08x" % struct.unpack("<4I", bytes.fromhex(h)) for p, h in PAIRS.items()}
    found = {p: set() for p in PAIRS}
    s = game.store()
    for path, ref in s.files.items():
        if "/design/conversations/companions/" not in path.lower() or not path.endswith(".uasset"):
            continue
        raw = s.read_chunk(ref) or b""
        for p, i in text_id.items():
            pat = rb'IsGlobalValue ' + i.encode() + rb' "GreaterThanOrEquals" (\d+)'
            found[p].update(int(m) for m in re.findall(pat, raw))
    return {p: sorted(v) for p, v in found.items()}


def read(d):
    """The four pairs, highest value first: {names, value, milestones, together}."""
    values, now = global_values(d), party(d)
    try:
        marks = milestones()
    except Exception:  # install not readable: the values still show
        marks = {}
    out = [
        {
            "names": [COMPANIONS[c] for c in p],
            "value": values.get(bytes.fromhex(h), 0),
            "milestones": marks.get(p, []),
            "together": all(c in now for c in p),
        }
        for p, h in PAIRS.items()
    ]
    return sorted(out, key=lambda r: -r["value"])


def check():
    last = None
    backups = sorted((Path(__file__).resolve().parent / "save-backups").glob("*/SaveGame.dat"))
    for f in backups:
        d = ts.load(f)
        values = global_values(d)
        row = ([COMPANIONS.get(c, c) for c in party(d)], [values.get(bytes.fromhex(h), 0) for h in PAIRS.values()])
        if row != last:
            print(f.parent.name, *row)
            last = row
    print(len(backups), "saves")


if __name__ == "__main__":
    if "--check" in sys.argv:
        check()
    else:
        for r in read(ts.load(ts.latest_save())):
            print(r)
