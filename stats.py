"""Weapon and armor stats for the Inventory, read from the game's blueprints (props.py) and the
player's skills, perks, flaws, traits and collectible cards in the save.

What the numbers are (patch 2.1.0, read from the game files and the exe 2026-12-05):
- Weapon kind: WeaponCategory on the weapon blueprint (WeaponCategory.Ranged.Pistol, ...).
- Fire mode and damage: the weapon's PrimaryMode subobject (class FireMode); magazine and reload:
  its AmmoPool subobject (class StandardAmmoPool). A derived blueprint overrides the subobject of
  the same name, so a value comes from the nearest layer that has it: the item, its parents, then
  the subobject's blueprint class. A zero-masked value is an explicit 0; a value set nowhere is the
  native default from the exe (FIRE_DEFAULTS, POOL_DEFAULTS).
- Mods and the weapon itself: WeaponStatModifiers [{RpgStat, Value, ModifierType, Group}], the list
  of the nearest blueprint that sets it (for a mod its per-weapon variant: the Force Charger for the
  machine pistol sets x0.9, and x0.9 is what matches the card). A mod's OverrideFireMode changes the
  fire mode.
- Stats: the game adds the multipliers of a stat as bonuses (x1.1 = +0.1, x0.6 = 1 - 1/0.6 =
  -0.667) and turns the sum back into one multiplier (exe 0x1440c93a0: 1 + x, or 1 / (1 - x) below
  zero). The machine pistol card fits only this, not a product of the multipliers.
- Guns skill: Guns_Skill.SkillStatMods, DamageRanged_Stat on a linear curve 0 -> 1.0, 20 -> 3.0,
  i.e. +0.1 per level up to 20. The level is the points in the save (save.skills).
- Player effects (card_effects): the StatModifierStatusEffect subobjects of the spells of the
  player's perks, flaws and traits (save.player_spells, once each) and of the collectible cards in
  the inventory (CardDetail.CardStatusBonus, once per card: one more "outgoing damage" card moved
  both checked cards by exactly +0.01). Counted: the always-on ones (DurationType 2, no
  Conditionals) whose attack filters pass on the card (_passes_on_card). A filter "not preview
  damage" fails (Sharpshooter: x1.3 at 20 m or more, x0.85 closer; shown as a note); a weapon
  category filter passes for that kind (CrabbleRancher: marksman rifles, pistols and shotguns, so
  the sniper rifle card is 0.1 lower); a creature-type filter sees the player, a human (a perk's
  +20 % on humans is on the card; the skill spells' bonuses on robots or creatures are not); other
  filters fail. A skill-scaled effect adds SkillCoefficient x the skill level (a perk's 1.0 + 0.025
  x Speech). A flaw's timed x0.6 damage (Duration 8) is not counted; its always-on magazine x1.5 is.
- Damage multiplier k: the Guns bonus and the bonuses of every DamageRanged_Stat and Damage_Stat
  multiplier (weapon, mods, player effects) summed into one. Separate products would give a k of
  2.25 where the cards measure 2.004 (2.00375 to 2.00451 from the two Trench Shotgun cards); the
  sum gives 2.00389 (four cards) and, with a fifth card, the 269 and 332 the cards showed then.
- Magazine bonus: AmmoPoolSize_Stat of the player effects, e.g. x1.5: the cards show 9, 5 and 8
  for pools of 6, 3 and 5.
- Not counted: gear spells (no damage effect on the armor and helmet worn 2026-12-05), companions,
  consumables. DamageModStat is null on every weapon checked.
- Armor rating: the armor's ArmorType (light/medium/heavy data asset) maps the armor Tier to a
  value, DamageThresholdForTier (heavy: 9, 13, 18, 22, 27, 32, 37 for tiers One to Seven).
- Effects of armor types and helmets: StatModifierStatusEffect subobjects of their spell
  blueprints (ArmorType.Spell, Item.ItemEquippedSpell), merged with the parent spell by name.

Card DPS (EItemStat::DPS, exe 0x141aff78c, automatic and semi-automatic fire):
  damage D = BaseDamage x projectiles x k (exe 0x141aff5fc), k = the damage multiplier above;
  shot time t = ShotTime + DelayFireTime + ReChamberTime when bRequiresReChamberOnFire;
  magazine M = RoundToInt(PoolSize x AmmoPoolSize_Stat), shots = M / AmmoPerShot;
  reload R (exe 0x142496608): EmptyReloadTime when bHasEmptyReload, else ReloadTime (break
    action: BreakActionReloadTimes[number of entries]), plus shells x FuelReloadTime when the pool
    reloads one shell at a time (AmmoReloadType Repeating);
  DPS = shots x D / (shots x t + R).
The shells counted in R are the magazine in the weapon's own stat context, which has the
player's magazine bonus only for the weapon in hand (save.weapon_in_hand): the Trench Shotgun card
was 267 (6 shells) while the sniper rifle was in hand and 252 (9 shells) while it was in hand.
Checked 2026-12-05 (Show Base Item Stats off, Guns 5) on every card there was: Charged Machine
Pistol 330 / 23 (x2), Prism Repeating Rifle 47 / 60, Sniper Rifle 55 / 88, Trench Shotgun 267 and
252 / 44 (x8), magazine 9, Triple Barrel Shotgun 248 / 30 (x8), magazine 5; all exact. After a
fifth damage card: Trench Shotgun 269, machine pistol 332 (in hand), both exact. The card
rounds half to even (exe: FNumberFormattingOptions of the DPS line, 0 decimals).
Burst fire takes another formula in the exe (not worked out): an estimate without reload, marked
approximate and not compared. Charge weapons: no DPS.
"""

import math
import re

import props
import usmap

FIRE_MODES = {1: "Automatic", 2: "Burst", 3: "Charge", 4: "Semi-automatic", 5: "Burst charge"}
TIERS = ["One", "Two", "Three", "Four", "Five", "Six", "Seven"]
MODIFIER = {0: "pre-add", 1: "multiplier", 2: "post-add"}
SHARPSHOOTER = {"MarksmanRifle", "SniperRifle", "AssaultRifle"}
GUNS_PER_LEVEL, GUNS_MAX_LEVEL = 0.1, 20
# stats whose bonuses the card adds into one damage multiplier (module docstring)
DAMAGE_STATS = ("DamageRanged_Stat", "Damage_Stat")
# what the card's creature-type filters see: the player (module docstring)
PLAYER_CREATURE = "CreatureType.Humanoid.Human"
DURATION_PERMANENT = 2  # StatModifierStatusEffect.DurationType of the always-on effects
MAX_PELLETS = 12  # the projectile count getter caps at 12
MAGAZINE, REPEATING, BREAK_ACTION = 0, 1, 2  # EAmmoReloadType
# native defaults (exe constructors) of what a blueprint does not set
FIRE_DEFAULTS = {"ShotTime": 1.0, "ReChamberTime": -1.0, "DelayFireTime": 0.0, "AmmoPerShot": 1, "ShotsPerShot": 1, "ShotsPerBurst": 3}
POOL_DEFAULTS = {"PoolSize": 10, "AmmoReloadType": MAGAZINE, "ReloadTime": 0.25, "bHasEmptyReload": 1,
                 "AmmoEmptyReloadType": MAGAZINE, "EmptyReloadTime": 0.25, "FuelReloadTime": 0.25}


def _num(v):
    return 0 if v is None else v


def _merge(layers):
    """Values of the nearest layer first; dicts (structs) merged field by field."""
    out = {}
    for vals in reversed(layers):
        for k, v in vals.items():
            if isinstance(v, dict) and isinstance(out.get(k), dict):
                out[k] = _merge([v, out[k]])
            else:
                out[k] = v
    return out


def _parse(z, i, cls):
    """Properties of export i read with a native class schema; None unless it reads to the end."""
    data = z.export_data(z.exports[i])
    sch = usmap.mappings().schema(cls)
    r = props.Reader(data, z.names)
    vals = r.properties(sch)
    if r.q != len(data) - 4:
        return None
    return {sch[k][0]: v for k, v in vals.items()}


def _stat(z, ref):
    """'DamageRanged_Stat' for an RpgStat reference."""
    if not isinstance(ref, tuple):
        return None
    return props.resolve(z, ref[1])[1]


def stat_label(name):
    """'ToxicityDepletionRate_Stat' -> 'Toxicity Depletion Rate'."""
    base = (name or "?").removesuffix("_Stat")
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", base)


def _modifiers(cdos, key):
    """[(stat, type, value)] of the nearest CDO that sets the list `key`."""
    for pkg, vals in cdos:
        if key in vals:
            z = props.package(pkg)
            return [(_stat(z, e.get("RpgStat")), _num(e.get("ModifierType")), _num(e.get("Value"))) for e in vals[key] or []]
    return []


def _subobject(cdos, prop, cls="FireMode"):
    """Layers (nearest first) of the subobject a CDO property points to, plus its class defaults;
    each layer read with the native class schema `cls` ({} where that does not read exactly)."""
    name = None
    for pkg, vals in cdos:
        v = vals.get(prop)
        if isinstance(v, tuple) and v[1] > 0:
            name = props.package(pkg).exports[v[1] - 1]["name"]
            break
    if name is None:
        return []
    layers, last = [], None
    for pkg, _vals in cdos:
        z = props.package(pkg)
        for i, e in enumerate(z.exports):
            if e["name"] == name:
                layers.append(_parse(z, i, cls) or {})
                last = (z, i)
    if last:
        c = last[0].export_entry(last[1])["class_index"]
        if c >> 62 == 2:
            cls_pkg = last[0].imported_packages()[(c >> 32) & 0x3FFFFFFF]
            ccdos, _nat = props.chain(cls_pkg)
            layers += [v for _p, v in ccdos]
    return layers


def _category_tag(cdos):
    """'WeaponCategory.Ranged.Pistol' of the nearest blueprint that sets it, or None."""
    for _pkg, vals in cdos:
        tag = (vals.get("WeaponCategory") or {}).get("TagName")
        if tag:
            return tag
    return None


def _category(cdos):
    tag = _category_tag(cdos)
    return tag.rsplit(".", 1)[-1] if tag else None


def bonus(m):
    """A stat multiplier as the bonus the game adds up: x1.1 -> +0.1, x0.6 -> -0.667."""
    return m - 1 if m >= 1 else 1 - 1 / m


def from_bonus(x):
    """Summed bonuses back to a multiplier (exe 0x1440c93a0): +0.5 -> x1.5, -0.5 -> x0.667."""
    return 1 + x if x >= 0 else 1 / (1 - x)


def round_int(x):
    """The game's RoundToInt (cvtss2si of 2x + 0.5, shifted right by one): halves round up."""
    return math.floor(x + 0.5)


def stat_value(base, effects, stat):
    """Value of `stat` from `base` and [(stat, type, value)]: (base + pre-adds) x the summed
    multiplier bonuses + post-adds. Only the multipliers were checked against the game cards."""
    pre = sum(v for s, t, v in effects if s == stat and t == 0)
    x = sum(bonus(v) for s, t, v in effects if s == stat and t == 1 and v > 0)
    post = sum(v for s, t, v in effects if s == stat and t == 2)
    return (base + pre) * from_bonus(x) + post


def _val(d, key, defaults):
    """Merged blueprint value: not set anywhere = native default, zero-masked (None) = 0."""
    return defaults[key] if key not in d else _num(d[key])


def weapon_base(path, mods):
    """Blueprint inputs of a weapon with its installed mods (no player stats): {kind, label, mode,
    base_damage, pellets, shot_time, ammo_per_shot, pool, effects, notes, ...}. Cached."""
    key = (path, tuple(mods))
    if key in _weapon_cache:
        return _weapon_cache[key]
    cdos, _nat = props.chain(path)
    kind = _category(cdos)
    fm = _merge(_subobject(cdos, "PrimaryMode"))
    pool = _merge(_subobject(cdos, "AmmoPool", "StandardAmmoPool")) if any("AmmoPool" in v for _p, v in cdos) else None
    mode = _num(fm.get("FireMode"))
    effects = _modifiers(cdos, "WeaponStatModifiers")
    for mp in mods:
        try:
            mcdos, _mnat = props.chain(mp)
        except Exception:
            continue
        effects += _modifiers(mcdos, "WeaponStatModifiers")
        for _p, v in mcdos:
            if v.get("OverrideFireMode"):
                mode = v["OverrideFireMode"]
                break
    pellets = min(round_int(stat_value(_val(fm, "ShotsPerShot", FIRE_DEFAULTS), effects, "GunShotsPerShot_Stat")), MAX_PELLETS)
    shot = _val(fm, "ShotTime", FIRE_DEFAULTS) + _val(fm, "DelayFireTime", FIRE_DEFAULTS)
    if fm.get("bRequiresReChamberOnFire"):
        shot += max(_val(fm, "ReChamberTime", FIRE_DEFAULTS), 0)  # unset = -1: not seen on a card
    notes, burst_rate = [], None
    if mode == 2:
        n = fm.get("ShotsPerBurst") or (round(_num(fm.get("BurstDuration")) / shot) + 1 if shot > 0 else 0)
        cycle = _num(fm.get("BurstDuration")) + _num(fm.get("PostBurstDelay"))
        burst_rate = n / cycle if cycle > 0 else None
        notes.append("Burst: the game card uses another formula (not worked out), so this DPS is approximate and not compared")
    elif mode in (3, 5):
        notes.append("Charge weapon: no DPS (depends on how long you charge)")
    out = {
        "kind": kind,
        "category": _category_tag(cdos),
        "label": stat_label(kind) if kind else "Other",
        "mode": FIRE_MODES.get(mode, "?"),
        "mode_id": mode,
        "base_damage": _num((fm.get("DamageDescription") or {}).get("BaseDamage")),
        "pellets": pellets,
        "shot_time": shot,
        "burst_rate": burst_rate,
        "ammo_per_shot": round_int(stat_value(_val(fm, "AmmoPerShot", FIRE_DEFAULTS), effects, "GunAmmoPerShot_Stat")),
        "pool": {k: _val(pool, k, POOL_DEFAULTS) for k in POOL_DEFAULTS} | {"BreakActionReloadTimes": dict(pool.get("BreakActionReloadTimes") or [])} if pool is not None else None,
        "effects": effects,
        "notes": notes,
        "sharpshooter": kind in SHARPSHOOTER,
    }
    _weapon_cache[key] = out
    return out


_weapon_cache = {}


def guns_bonus(level):
    """Guns_Skill.SkillStatMods: DamageRanged_Stat x curve(level), linear 0 -> 1.0, 20 -> 3.0."""
    return GUNS_PER_LEVEL * min(level, GUNS_MAX_LEVEL)


def _tag_matches(tag, filter_tag):
    """A gameplay tag matches a filter tag that is it or one of its parents."""
    return bool(tag) and bool(filter_tag) and (tag == filter_tag or tag.startswith(filter_tag + "."))


def _passes_on_card(cls, vals, category):
    """Does an attack filter pass when the item card computes its damage (preview, no target)?
    Read from the cards of 2026-12-05: the not-preview filter fails (Sharpshooter), weapon category
    filters pass for the weapon's kind (CrabbleRancher), creature-type filters see the player, a
    human (FaceReader's +20 % on humans is on the card; the same filter for robots, creatures or
    "not the player" is not). Any other filter, or settings not seen on these, counts as failing."""
    if cls == "AttackFilterConditional_IsPreviewDamage":
        ok = True
    elif cls == "AttackFilterConditional_IsWeapon":
        if any(k in vals for k in ("HasMods", "ModCount", "bCompareMagPercent", "Skill")):
            return False
        ok = _tag_matches(category, (vals.get("WeaponCategory") or {}).get("TagName"))
    elif cls == "AttackFilterConditional_IsCreatureType":
        ok = any(_tag_matches(PLAYER_CREATURE, t) for t in vals.get("CreatureTypes") or [])
    elif cls == "AttackFilterConditional_IsPlayer":
        ok = True
    else:
        return False
    return not ok if vals.get("bNot") else ok


def card_effects(spells, skills, category):
    """[(stat, type, value)] of the player's spells as the item card of a weapon of `category`
    counts them: always-on effects (DurationType permanent, no other conditions) whose attack
    filters pass on the card. `spells` = [(spell blueprint, times applied)], `skills` = save.skills.
    A skill-scaled effect adds SkillCoefficient x the skill level to its value (SpaceRanger:
    1.0 + 0.025 x Speech)."""
    import save

    out = []
    for path, times in spells:
        for e in spell_effects(path).values():
            if not e.get("stat") or e.get("duration_type") != DURATION_PERMANENT or e.get("other_conditions"):
                continue
            if not all(_passes_on_card(c, v, category) for c, v in e.get("filters", [])):
                continue
            value = e.get("value", 0)
            if e.get("coef") and e.get("skill") is not None and e["skill"] < len(save.SKILLS):
                value += e["coef"] * skills.get(save.SKILLS[e["skill"]], 0)
            out += [(e["stat"], e.get("type", 0), value)] * times
    return out


def card_spells(inventory):
    """[(spell blueprint, count)] of the collectible cards in the inventory (save.inventory) whose
    CardDetail.CardStatusBonus is a spell: each card applies it once (Tossball cards: one more
    "outgoing damage" card moved both checked cards by +0.01, 2026-12-05)."""
    out = {}
    for r in inventory:
        if "/Collectibles/" not in r["path"] and "Card" not in r["path"]:
            continue
        try:
            cdos, _nat = props.chain(r["path"])
        except Exception:
            continue
        for pkg, vals in cdos:
            ref = (vals.get("CardDetail") or {}).get("CardStatusBonus")
            if isinstance(ref, tuple):
                spell = props.resolve(props.package(pkg), ref[1])[0]
                if spell:
                    out[spell] = out.get(spell, 0) + (r["count"] or 1)
                break
    return sorted(out.items())


def reload_time(pool, count):
    """Card reload seconds (exe 0x142496608) of a StandardAmmoPool, `count` = magazine size in the
    weapon's own stat context (see the module docstring)."""
    empty = pool["bHasEmptyReload"]
    kind = pool["AmmoEmptyReloadType"] if empty else pool["AmmoReloadType"]
    if kind in (MAGAZINE, REPEATING):
        base = pool["EmptyReloadTime"] if empty else pool["ReloadTime"]
    elif kind == BREAK_ACTION:
        table = pool["BreakActionReloadTimes"]
        base = table.get(len(table), 0)
    else:
        base = 0
    if pool["AmmoReloadType"] == REPEATING:
        base += count * pool["FuelReloadTime"]
    return base


def card_dps(b, k, mag_effects, in_hand):
    """(DPS, magazine, reload seconds, shells counted in the reload) as the game card computes it
    (exe 0x141aff78c) for weapon_base `b`, damage multiplier `k`; None for burst and charge."""
    pool = b["pool"]
    damage = b["base_damage"] * b["pellets"] * k
    if b["mode_id"] not in (1, 4) or pool is None or b["shot_time"] <= 0:
        return None
    weapon_only = [e for e in b["effects"] if e[0] == "AmmoPoolSize_Stat"]
    mag = round_int(stat_value(pool["PoolSize"], weapon_only + mag_effects, "AmmoPoolSize_Stat"))
    count = mag if in_hand else round_int(stat_value(pool["PoolSize"], weapon_only, "AmmoPoolSize_Stat"))
    reload = reload_time(pool, count)
    rate = 1 / b["shot_time"]
    if b["ammo_per_shot"] == 0:
        return rate * damage, mag, reload, count
    shots = mag // b["ammo_per_shot"]
    total = shots / rate + reload
    return (shots * damage / total if total > 0 else 0), mag, reload, count


def weapon(path, mods, skills, perks=(), spells=(), in_hand=False):
    """weapon_base + the card's damage multiplier, damage per projectile and DPS for the player's
    skills (save.skills), perks (names, for the notes) and spells (perks, flaws, traits and cards:
    [(spell blueprint, times)]); `in_hand` = the weapon is in the player's hands (save.weapon_in_hand)."""
    b = dict(weapon_base(path, mods))
    guns = skills.get("Guns", 0)
    effects = card_effects(tuple(spells), skills, b["category"])
    x = guns_bonus(guns)
    x += sum(bonus(v) for s, t, v in b["effects"] + effects if s in DAMAGE_STATS and t == 1 and v > 0)
    k = from_bonus(x)
    b["damage"] = b["base_damage"] * k
    b["guns"] = guns
    b["notes"] = list(b["notes"])
    mag_effects = [e for e in effects if e[0] == "AmmoPoolSize_Stat"]
    card = card_dps(b, k, mag_effects, in_hand)
    b["dps"], b["rate"], b["estimate"] = None, None, False
    if card:
        b["dps"], b["magazine"], b["reload"], count = card
        b["rate"] = 1 / b["shot_time"]
        other = card_dps(b, k, mag_effects, not in_hand)
        if round(other[0]) != round(card[0]):
            here, there = ("in your hands", "when it is not") if in_hand else ("when it is not in your hands", "in your hands")
            b["notes"].append(
                f"The game card shows {round(card[0])} {here} and {round(other[0])} {there}: "
                f"the reload counts {count} or {other[3]} shells")
    elif b["burst_rate"]:  # burst: shots per burst / (burst + pause), no reload; an estimate
        b["rate"] = b["burst_rate"]
        b["dps"] = b["damage"] * b["pellets"] * b["burst_rate"]
        b["estimate"] = True
    if "Sharpshooter" in perks and b["sharpshooter"]:
        b["notes"].append("Sharpshooter: +30% damage at 20 m or more, -15% closer (not on the game card)")
    return b


# --- armor ---------------------------------------------------------------------------------


def spell_effects(path, depth=0):
    """{subobject name: {stat, type, value}} of a spell blueprint's stat modifiers, merged with
    its parent spells (the nearer one wins field by field)."""
    z = props.package(path)
    if z is None or depth > 6:
        return {}
    own, parent = {}, {}
    for i, e in enumerate(z.exports):
        ent = z.export_entry(i)
        c = ent["class_index"]
        if c >> 62 == 1 and (props.script().get(c) or "").endswith(".StatModifierStatusEffect"):
            vals = _parse(z, i, "StatModifierStatusEffect")
            if vals is None:
                continue
            sm = vals.get("StatModifier") or {}
            d = {}
            if "RpgStat" in sm:
                d["stat"] = _stat(z, sm["RpgStat"])
            if "ModifierType" in sm:
                d["type"] = _num(sm["ModifierType"])
            if "Value" in sm:
                d["value"] = _num(sm["Value"])
            if vals.get("AttackFilterConditionals") or vals.get("Conditionals"):
                d["conditional"] = True
            if vals.get("Conditionals"):
                d["other_conditions"] = True
            if "DurationType" in vals:
                d["duration_type"] = _num(vals["DurationType"])
            if "Skill" in vals:
                d["skill"] = _num(vals["Skill"])
            if "SkillCoefficient" in vals:
                d["coef"] = _num(vals["SkillCoefficient"])
            filters = []
            for ref in vals.get("AttackFilterConditionals") or []:
                if isinstance(ref, tuple) and ref[1] > 0:
                    fc = z.export_entry(ref[1] - 1)["class_index"]
                    fcls = (props.script().get(fc) or "?").rsplit(".", 1)[-1] if fc >> 62 == 1 else "?"
                    filters.append((fcls, _parse(z, ref[1] - 1, fcls) if fcls != "?" else {}))
                else:
                    filters.append(("?", {}))
            if filters:
                d["filters"] = filters
            own[e["name"]] = d
        elif e["name"].startswith("Default__") and ent["template"] >> 62 == 2:
            t = ent["template"]
            parent = spell_effects(z.imported_packages()[(t >> 32) & 0x3FFFFFFF], depth + 1)
    out = {k: dict(v) for k, v in parent.items()}
    for k, v in own.items():
        out[k] = {**out.get(k, {}), **v}
    return out


def effect_text(e):
    v, t = e.get("value", 0), e.get("type", 0)
    amount = f"x{v:g}" if t == 1 else f"{v:+g}"
    return f"{stat_label(e.get('stat'))} {amount}" + (" (conditional)" if e.get("conditional") else "")


def _spell_texts(z, ref):
    pkg, _name = props.resolve(z, ref[1]) if isinstance(ref, tuple) else (None, None)
    if not pkg or pkg == "/Script":
        return []
    return [effect_text(e) for e in spell_effects(pkg).values() if e.get("stat")]


def armor(path):
    """{kind (Light/Medium/Heavy), tier, rating, effects} of body armor or a helmet; helmets have
    no ArmorType and so no rating. Cached per path."""
    if path not in _armor_cache:
        _armor_cache[path] = _armor(path)
    return _armor_cache[path]


_armor_cache = {}


def _armor(path):
    cdos, _nat = props.chain(path)
    out = {"kind": None, "tier": None, "rating": None, "effects": []}
    tier = next((_num(v["Tier"]) for _p, v in cdos if "Tier" in v), None)
    out["tier"] = tier + 1 if tier is not None else None
    for pkg, vals in cdos:
        ref = vals.get("ArmorType")
        if not isinstance(ref, tuple):
            continue
        tpath, _n = props.resolve(props.package(pkg), ref[1])
        tz = props.package(tpath) if tpath else None
        if tz is None:
            break
        ti = next((i for i, e in enumerate(tz.exports) if e["name"] == tpath.rsplit("/", 1)[-1]), 0)
        t = _parse(tz, ti, "ArmorType") or {}
        out["kind"] = ((t.get("ArmorTypeTag") or {}).get("TagName") or "").rsplit(".", 1)[-1] or None
        table = dict(t.get("DamageThresholdForTier") or [])
        if tier is not None and tier < len(TIERS):
            out["rating"] = table.get(f"EItemTier::{TIERS[tier]}")
        if t.get("Spell"):
            out["effects"] += _spell_texts(tz, t["Spell"])
        break
    for pkg, vals in cdos:
        if isinstance(vals.get("ItemEquippedSpell"), tuple):
            out["effects"] += _spell_texts(props.package(pkg), vals["ItemEquippedSpell"])
            break
    return out
