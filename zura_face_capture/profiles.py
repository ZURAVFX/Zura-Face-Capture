# SPDX-FileCopyrightText: 2026 ZURAVFX
# SPDX-License-Identifier: GPL-3.0-or-later
"""Facial profiles for imported meshes. All left/right labels are anatomical."""
import re
import numpy as np
from .metahuman import CHANNELS

PROFILES = (
    ("AUTO", "Auto detect", "Inspect the character's actual shape keys"),
    ("CC", "Character Creator", "CC5 HD, Extended, Standard and numbered ARKit exports"),
    ("MH", "MetaHuman", "Baked CTRL_expressions keys or ARKit-compatible exports"),
    ("GENERIC", "OpenXR / ARKit", "Named relative shape keys and optional custom mappings"),
)
LABELS = dict((key, label) for key, label, _ in PROFILES)


def normalise(name):
    return "".join(c.lower() for c in name if c.isalnum())


def token(name):
    # Some exporters add a namespace or their mesh name before each morph.
    name = re.split(r"[:|]", name)[-1]
    return normalise(re.sub(r"^(?:CC_Base_[^.]+\.|blendShape\d*\.)", "", name, flags=re.I))


def detect(names):
    tokens = {token(n) for n in names}
    if any(t.startswith("ctrlexpressions") for t in tokens):
        return "MH"
    if tokens.intersection({
        "a25jawopen", "a01browinnerup", "a14eyeblinkleft", "browraiseinnerl",
        "browraiseinl", "mouthfunnelul", "mouthfunnelupl", "mouthpuckerupl",
        "eyellookl", "eyelookleftl", "jawclenchl", "mouthcornerpulll", "turnjawdown",
    }) or any(n.lower().startswith(("jaw_open", "eye_blink_l", "mouth_smile_l")) for n in names):
        return "CC"
    return "GENERIC"


def _cc_channels():
    m = {
        "Jaw_Open": "jaw_drop", "Jaw_L": "jaw_sideways_left", "Jaw_R": "jaw_sideways_right",
        "Jaw_Fwd": "jaw_thrust", "Turn_Jaw_Down": "jaw_drop",
        "Mouth_L": "mouth_left", "Mouth_R": "mouth_right", "Mouth_Close": "lips_toward",
        "Mouth_Chin_Up": "chin_raiser_b", "Mouth_Shrug_Lower": "chin_raiser_b",
        "Mouth_Shrug_Upper": "chin_raiser_t", "Tongue_L": "tongue_left", "Tongue_R": "tongue_right",
    }
    # Extended and HD use different names, especially for quadrant controls.
    bilateral = {
        "Brow_Down Brow_Drop": "brow_lowerer",
        "Brow_Raise_In Brow_Raise_Inner": "inner_brow_raiser",
        "Brow_Raise_Outer": "outer_brow_raiser",
        "Eye_Blink": "eyes_closed", "Eye_Squint Eye_Lid_Press": "lid_tightener",
        "Eye_Wide Eye_Widen": "upper_lid_raiser", "Eye_Cheek_Raise Cheek_Raise": "cheek_raiser",
        "Nose_Sneer Nose_Wrinkle": "nose_wrinkler",
        "Cheek_Puff Mouth_Cheek_Blow": "cheek_puff", "Cheek_Suck Mouth_Cheek_Suck": "cheek_suck",
        "Mouth_Smile Mouth_Corner_Pull": "lip_corner_puller",
        "Mouth_Frown Mouth_Corner_Depress": "lip_corner_depressor",
        "Mouth_Dimple": "dimpler", "Mouth_Stretch": "lip_stretcher",
        "Mouth_Press Mouth_Lips_Press": "lip_pressor", "Mouth_Tighten": "lip_tightener",
        "Mouth_Up_Upper Mouth_UpperLip_Raise": "upper_lip_raiser",
        "Mouth_Down_Lower Mouth_LowerLip_Depress": "lower_lip_depressor",
    }
    for side in "LR":
        s = side.lower()
        for targets, src in bilateral.items():
            for k in targets.split():
                m[k+"_"+side] = src+"_"+s
        for direction, label in (("left", "L"), ("right", "R"), ("up", "Up"), ("down", "Down")):
            src = f"eyes_look_{direction}_{s}"
            m[f"Eye_{side}_Look_{label}"] = src
            m[f"Eye_Look_{direction.title()}_{side}"] = src
        for q, direction, word, src in (("U", "Up", "Upper", "t"), ("D", "Down", "Lower", "b")):
            m[f"Mouth_Funnel_{direction}_{side}"] = m[f"Mouth_Funnel_{q}{side}"] = "lip_funneler_"+s+src
            m[f"Mouth_Pucker_{direction}_{side}"] = m[f"Mouth_Lips_Purse_{q}{side}"] = "lip_pucker_"+s
            m[f"Mouth_Roll_In_{word}_{side}"] = m[f"Mouth_{word}Lip_RollIn_{side}"] = "lip_suck_"+s+src
            m[f"Mouth_Lips_Tighten_{q}{side}"] = "lip_tightener_"+s
            m[f"Mouth_Lips_Towards_{q}{side}"] = "lips_toward"
            m[f"Jaw_Chin_Raise_{q}{side}"] = "chin_raiser_"+src
    return {normalise(k): v for k, v in m.items()}


CC = _cc_channels()
MH = {normalise(k): v for k, v in CHANNELS.items()}


def canonical(name):
    """Common exporters add numbering, namespaces and vendor prefixes."""
    k = token(name)
    k = re.sub(r"^(?:a\d{2}|ectrlv?|ctrlv|arkit|blendshapes?|bsface|facialbs)(?=[a-z])", "", k)
    for prefix in ("facial", "faceit", "ccbasebody", "bs", "face"):
        if k.startswith(prefix) and k[len(prefix):].startswith(
                ("mouth","jaw","cheek","eye","brow","tongue","nose")):
            k = k[len(prefix):]
            break
    return k


def common(source, base):
    """Equivalent vendor names. Never guess using a substring or fuzzy match."""
    aliases = {}

    def add(names, *fields):
        if all(k in source for k in fields):
            values = source[fields[0]] if len(fields) == 1 else np.mean([source[k] for k in fields], axis=0)
            for name in names.split():
                aliases[normalise(name)] = values

    add("Blink EyesClosed EyeBlink Fcl_EYE_Close", "eyes_closed_l","eyes_closed_r")
    add("Smile MouthSmile Fcl_MTH_Smile", "lip_corner_puller_l","lip_corner_puller_r")
    add("MouthOpen OpenMouth OpenJaw Jaw_Drop", "jaw_drop")
    add("MouthShrugUpper", "chin_raiser_t")
    add("MouthShrugLower", "chin_raiser_b")
    add("LipsPucker Pucker", "lip_pucker_l","lip_pucker_r")
    for side, word in (("l","Left"), ("r","Right")):
        add(f"Blink_{side} Blink{word} EyeClose_{side} EyeClosed{word} EyesClosed{word} "
            f"Fcl_EYE_Close_{side} vrc_blink_{word} EyesClosed_{side}", "eyes_closed_"+side)
        add(f"MouthSmileSimple_{side} Smile{word} Smile_{side} SmileWide_{side}", "lip_corner_puller_"+side)
        add(f"MouthFrownSimple_{side} Frown_{side} Frown{word}", "lip_corner_depressor_"+side)
        add(f"MouthPucker_{side}", "lip_pucker_"+side)
        add(f"CheekPuff_{side}", "cheek_puff_"+side)
        add(f"BrowInnerUp_{side} BrowInnerUp{word} BrowsInnerUp_{side}", "inner_brow_raiser_"+side)
        add(f"BrowsDown_{side}", "brow_lowerer_"+side)
        add(f"BrowsOuterUp_{side}", "outer_brow_raiser_"+side)
        add(f"MouthFunnel_{side}", "lip_funneler_"+side+"b","lip_funneler_"+side+"t")
        add(f"EyeLookUp{word} EyesUp_{side}", "eyes_look_up_"+side)
        add(f"EyeLookDown{word} EyesDown_{side}", "eyes_look_down_"+side)
        for prefix in ("eye", "brow", "cheek", "mouth", "nose"):
            for key,value in base.items():
                if key.startswith(prefix) and key.endswith(word.lower()):
                    aliases[side + key[:-len(word)]] = value
    return aliases


def resolve(names, profile, source, base):
    if profile == "AUTO":
        profile = detect(names)
    if profile not in LABELS:
        raise ValueError("Unknown character profile")
    aliases = {"CC": CC, "MH": MH}.get(profile, {})
    common_keys = common(source, base)
    pairs = {}
    for name in names:
        k = canonical(name)
        if k in aliases and aliases[k] in source:
            pairs[name] = source[aliases[k]]
        elif k in base:
            pairs[name] = base[k]
        elif k in common_keys:
            pairs[name] = common_keys[k]
        elif name in source:
            pairs[name] = source[name]
    return pairs
