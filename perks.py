"""Names of perks as the game shows them, read from the install (2026-12-25).

The save holds internal names, which often differ from the game's: BigJackpots is Lucky Strikes.
A perk's blueprint has the text id of its name; the text is in the first table of the base game's
Text_enus, or in one of the DLC's tables. Checked on all 92 perks of the base game and all 16 of
the DLC: every id was found, the DLC's in exactly one table each.
"""

import functools

import game
import props

# folder of the perk blueprints, text file
SOURCES = (("/Game/Blueprints/Perks/Player/", "BaseGame"), ("/Game/ARX1_Content/Blueprints/Perks/", "ARX1"))


@functools.lru_cache(maxsize=None)
def name(internal):
    """The game's name of a perk (internal name as in save.perks), or None when it isn't found."""
    for folder, source in SOURCES:
        path = f"{folder}Perk_Player_{internal}"
        if game.package_bytes(path) is None:
            continue
        sid = props.chain(path)[0][0][1]["Name"]["StringID"]
        tables = game.text_tables(source)
        found = [t[sid] for t in (tables[:1] if source == "BaseGame" else tables) if sid in t]
        return found[0] if len(found) == 1 else None
    return None


def names(internals):
    """{internal name: the game's name} of the perks whose name is found."""
    out = {}
    for i in internals:
        try:
            n = name(i)
        except Exception:  # a patch moved something: the page has its own fallback, the rest must still load
            n = None
        if n:
            out[i] = n
    return out
