"""Shared English expression normalization, inflection, and possessive-aware matcher.

Used by both `core/link_manager.py` (PatternMatcher) and `core/dark_matter_scanner.py`
to avoid false negatives from tense inflections (lose -> lost), possessive slots
(one's / A's -> my/your/his/her/their/John's), object slots (A / sb / sth), and
separable phrasal verbs (put off <-> put it off).
"""
from __future__ import annotations

import functools
import html
import re
from typing import Dict, List, Optional, Set

# Adapted from scripts/cloze_core_irregulars.js so Python matching and Anki card JS
# share the same irregular verb coverage.
IRREGULAR_VERB_GROUPS: tuple[str, ...] = (
    "be is are was were am been being",
    "get gets getting got gotten",
    "take takes taking took taken",
    "make makes making made",
    "give gives giving gave given",
    "come comes coming came",
    "go goes going went gone",
    "see sees seeing saw seen",
    "have has having had",
    "run runs running ran",
    "keep keeps keeping kept",
    "find finds finding found",
    "fall falls falling fell fallen",
    "break breaks breaking broke broken",
    "bring brings bringing brought",
    "buy buys buying bought",
    "catch catches catching caught",
    "choose chooses choosing chose chosen",
    "do does doing did done",
    "draw draws drawing drew drawn",
    "drive drives driving drove driven",
    "feel feels feeling felt",
    "fly flies flying flew flown",
    "grow grows growing grew grown",
    "hear hears hearing heard",
    "hold holds holding held",
    "know knows knowing knew known",
    "leave leaves leaving left",
    "lose loses losing lost",
    "pay pays paying paid",
    "put puts putting",
    "read reads reading",
    "say says saying said",
    "send sends sending sent",
    "show shows showing showed shown",
    "speak speaks speaking spoke spoken",
    "spend spends spending spent",
    "stand stands standing stood",
    "tell tells telling told",
    "think thinks thinking thought",
    "wear wears wearing wore worn",
    "win wins winning won",
    "write writes writing wrote written",
    "freeze freezes freezing froze frozen",
    "throw throws throwing threw thrown",
    "lend lends lending lent",
    "speed speeds speeding sped",
    "swear swears swearing swore sworn",
    "bite bites biting bit bitten",
    "hide hides hiding hid hidden",
    "wake wakes waking woke woken",
    "strike strikes striking struck",
    "steal steals stealing stole stolen",
    "shake shakes shaking shook shaken",
    "blow blows blowing blew blown",
    "forget forgets forgetting forgot forgotten",
    "forgive forgives forgiving forgave forgiven",
    "tear tears tearing tore torn",
    "bear bears bearing bore born borne",
    "ride rides riding rode ridden",
    "rise rises rising rose risen",
    "arise arises arising arose arisen",
    "sink sinks sinking sank sunk",
    "shrink shrinks shrinking shrank shrunk",
    "spin spins spinning spun",
    "swing swings swinging swung",
    "bind binds binding bound",
    "feed feeds feeding fed",
    "flee flees fleeing fled",
    "sweep sweeps sweeping swept",
    "stick sticks sticking stuck",
    "dig digs digging dug",
    "bleed bleeds bleeding bled",
    "breed breeds breeding bred",
    "kneel kneels kneeling knelt",
    "creep creeps creeping crept",
    "weep weeps weeping wept",
    "cling clings clinging clung",
    "fling flings flinging flung",
    "sting stings stinging stung",
    "string strings stringing strung",
    "wring wrings wringing wrung",
    "spit spits spitting spat",
    "spill spills spilling spilt spilled",
    "leap leaps leaping leapt leaped",
    "bid bids bidding",
    "forbid forbids forbidding forbade forbidden",
    "undergo undergoes undergoing underwent undergone",
    "undertake undertakes undertaking undertook undertaken",
    "overcome overcomes overcoming overcame",
    "withdraw withdraws withdrawing withdrew withdrawn",
    "withhold withholds withholding withheld",
    "uphold upholds upholding upheld",
    "lay lays laying laid",
    "lie lies lying lay lain lied",
    "set sets setting",
    "cut cuts cutting",
    "let lets letting",
    "hit hits hitting",
    "sit sits sitting sat",
    "meet meets meeting met",
    "lead leads leading led",
    "build builds building built",
    "begin begins beginning began begun",
    "seek seeks seeking sought",
    "sell sells selling sold",
    "teach teaches teaching taught",
    "become becomes becoming became",
    "mean means meaning meant",
    "hang hangs hanging hung",
    "shoot shoots shooting shot",
    "shut shuts shutting",
    "sing sings singing sang sung",
    "swim swims swimming swam swum",
    "drink drinks drinking drank drunk",
    "eat eats eating ate eaten",
    "rid rids ridding",
    "slide slides sliding slid",
    "split splits splitting",
    "spread spreads spreading",
    "thrust thrusts thrusting",
    "burst bursts bursting",
    "cast casts casting",
    "cost costs costing",
    "deal deals dealing dealt",
    "dream dreams dreaming dreamt dreamed",
    "light lights lighting lit lighted",
    "mistake mistakes mistaking mistook mistaken",
    "overtake overtakes overtaking overtook overtaken",
    "prove proves proving proved proven",
    "quit quits quitting",
    "shed sheds shedding",
    "slay slays slaying slew slain",
    "sow sows sowing sowed sown",
    "stride strides striding strode stridden",
    "sweat sweats sweating",
    "tread treads treading trod trodden",
    "understand understands understanding understood",
    "wind winds winding wound",
    "fight fights fighting fought",
    "swell swells swelling swelled swollen",
    "oversleep oversleeps oversleeping overslept",
    "sleep sleeps sleeping slept",
)


def _build_irregular_map() -> Dict[str, str]:
    mapping: Dict[str, str] = {}
    for group in IRREGULAR_VERB_GROUPS:
        forms = group.split()
        base = forms[0]
        if base == "be":
            pat = r"(?:be|am|is|are|was|were|been|being|'s|'re|'m)"
        elif base == "have":
            pat = r"(?:have|has|had|having|'ve|'d)"
        else:
            pat = r"(?:" + "|".join(re.escape(f) for f in forms) + r")"
        for form in forms:
            mapping.setdefault(form, pat)
    return mapping


IRREGULAR_VERBS: Dict[str, str] = _build_irregular_map()

PREPOSITIONS_AND_ARTICLES: Set[str] = {
    "of", "in", "on", "at", "to", "for", "with", "by", "from",
    "up", "out", "over", "off", "into", "about", "through", "between",
    "among", "after", "before", "against", "under", "below", "above",
    "behind", "beyond", "down", "near", "toward", "upon", "onto",
    "across", "along", "around", "until", "since", "during", "without",
    "within", "a", "an", "the", "and", "or", "as", "than", "it",
}

SEPARABLE_PARTICLES: Set[str] = {
    "up", "out", "off", "on", "in", "down", "over", "away", "back",
    "around", "along", "through", "apart", "aside", "forth",
}

TOO_COMMON_SINGLE_VERBS: Set[str] = {
    "see", "do", "make", "get", "go", "take", "have", "say", "tell", "know",
}

DITRANSITIVE_VERBS: Set[str] = {
    "give", "tell", "show", "lend", "offer", "hand", "bring", "send", "pay", "do", "make", "get",
}

INDIRECT_OBJ_PRONOUN = r"(?:\s+(?:me|you|him|her|us|them))?"

POSSESSIVE_PRONOUNS: Set[str] = {
    "my", "your", "his", "her", "its", "our", "their", "one's",
}

REFLEXIVE_PRONOUNS: Set[str] = {
    "myself", "yourself", "himself", "herself", "itself",
    "ourselves", "yourselves", "themselves", "oneself",
}

POSSESSIVE_SLOTS_LOWER: Set[str] = {
    "one's", "someone's", "somebody's", "sb's", "sth's",
}

OBJECT_SLOTS_LOWER: Set[str] = {
    "someone", "somebody", "sb", "something", "sth",
}

UPPER_NP_SLOTS: Set[str] = {"A", "B", "C", "X", "Y"}
UPPER_POSS_SLOTS: Set[str] = {"A'S", "B'S", "C'S", "X'S", "Y'S"}

# Short NP for slots / separable objects: disallow clause conjunctions & punctuation.
_NON_BOUNDARY_WORD = r"(?!(?:and|or|but|that|which|who|whom|whose|when|where|while|if|because|although|though)\b)[a-zA-Z0-9'-]+"

NOUN_PHRASE_PATTERN = (
    r"(?:(?:i|you|he|she|it|we|they|me|him|her|us|them|this|that|these|those)"
    rf"|(?:the\s+|a\s+|an\s+|my\s+|your\s+|his\s+|her\s+|its\s+|our\s+|their\s+|this\s+|that\s+)?{_NON_BOUNDARY_WORD}(?:\s+{_NON_BOUNDARY_WORD}){{0,2}})"
)

SEPARABLE_GAP_PATTERN = (
    rf"(?:\s+(?:(?:me|you|him|her|it|us|them|this|that|these|those)|(?:{_NON_BOUNDARY_WORD}(?:\s+{_NON_BOUNDARY_WORD}){{0,2}})))?"
)

POSSESSIVE_PATTERN = (
    r"(?:my|your|his|her|its|our|their|one's|someone's|somebody's|[a-zA-Z][a-zA-Z'-]*'s)"
)

REFLEXIVE_PATTERN = (
    r"(?:myself|yourself|himself|herself|itself|ourselves|yourselves|themselves|oneself)"
)

ADVERB_TOKEN = (
    r"(?:way|far|really|so|much|well|still|just|quite|completely|totally|fairly|already|"
    r"never|always|definitely|certainly|not|n't|almost|hardly|barely|scarcely|more|less|too|even)"
)
OPTIONAL_ADVERB = rf"(?:\s+{ADVERB_TOKEN}(?:\s+{ADVERB_TOKEN})?)?"

INDEX_PREFIX_LEN = 3


def normalize_text(raw: str) -> str:
    """Unescape HTML entities, normalize smart quotes/NBSP, strip HTML tags, collapse spaces."""
    if not raw:
        return ""
    text = html.unescape(raw)
    text = text.replace("\xa0", " ")
    text = text.replace("\u2018", "'").replace("\u2019", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def is_possessive_slot(token: str) -> bool:
    c = token.strip(".,!?;:\"()[]{}")
    if c.upper() in UPPER_POSS_SLOTS and c[0].isupper():
        return True
    return c.lower() in POSSESSIVE_SLOTS_LOWER


def is_object_slot(token: str) -> bool:
    c = token.strip(".,!?;:\"()[]{}")
    if c in UPPER_NP_SLOTS:
        return True
    return c.lower() in OBJECT_SLOTS_LOWER


def is_reflexive_slot(token: str) -> bool:
    c = token.strip(".,!?;:\"()[]{}").lower()
    return c == "oneself"


def is_verb_slot(token: str) -> bool:
    c = token.strip(".,!?;:\"()[]{}").upper()
    return c in ("V", "V-ING", "V_ING", "V-ED", "V_ED")


def is_any_slot(token: str) -> bool:
    return (
        is_possessive_slot(token)
        or is_object_slot(token)
        or is_reflexive_slot(token)
        or is_verb_slot(token)
    )


def verb_to_regex(token: str) -> str:
    low = token.lower()
    if low in IRREGULAR_VERBS:
        return IRREGULAR_VERBS[low]
    if low.endswith("e") and len(low) > 2:
        base = low[:-1]
        return rf"{re.escape(base)}(?:e|ed|es|ing)"
    if low.endswith("y") and len(low) > 2 and low[-2] not in "aeiou":
        base = low[:-1]
        return rf"(?:{re.escape(base)}(?:y|ies|ied|ying)|{re.escape(low)})"
    # Allow final consonant doubling (stop -> stopped, plan -> planning)
    if len(low) >= 3 and low[-1] in "bdgmnprt" and low[-2] in "aeiou" and low[-3] not in "aeiou":
        dbl = re.escape(low + low[-1])
        return rf"(?:{re.escape(low)}(?:s|ed|es|ing)?|{dbl}(?:ed|ing))"
    return rf"{re.escape(low)}(?:s|ed|es|ing)?"


def content_token_to_regex(token: str) -> str:
    """Allow light plural/possessive inflection on trailing/content nouns (mind -> minds)."""
    low = token.lower()
    if low in IRREGULAR_VERBS:
        return IRREGULAR_VERBS[low]
    if low in PREPOSITIONS_AND_ARTICLES or len(low) <= 2:
        return re.escape(low)
    if "-" in low:
        return r"[\s-]".join(re.escape(p) for p in low.split("-") if p)
    if low.endswith("y") and len(low) > 2 and low[-2] not in "aeiou":
        base = low[:-1]
        return rf"(?:{re.escape(base)}(?:y|ies)|{re.escape(low)})"
    return rf"{re.escape(low)}(?:s|es)?"


def expand_slash_variants(raw: str) -> List[str]:
    """Expand slash-delimited alternatives into clean candidate strings.

    Examples:
        "get / give the low-down" -> ["get the low-down", "give the low-down"]
        "a fast / quick buck" -> ["a fast buck", "a quick buck"]
        "a dry run / dummy run" -> ["a dry run", "a dummy run"]
    """
    cleaned = normalize_text(raw)
    cleaned = re.sub(r"\(.*?\)", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return []
    if "/" not in cleaned:
        return [cleaned]

    # Single slash with surrounding spaces: infer shared prefix/suffix
    if " / " in cleaned and cleaned.count("/") == 1:
        left_raw, right_raw = [p.strip() for p in cleaned.split("/", 1)]
        left_toks = left_raw.split()
        right_toks = right_raw.split()
        if not left_toks or not right_toks:
            return [cleaned.replace("/", " ").strip()]
        # Case A: "a dry run / dummy run" (right ends with same token as left, len(right) < len(left))
        if len(right_toks) >= 2 and len(left_toks) > len(right_toks) and left_toks[-1].lower() == right_toks[-1].lower():
            prefix = left_toks[: len(left_toks) - len(right_toks)]
            return [" ".join(left_toks), " ".join(prefix + right_toks)]
        # Case B: "get / give the low-down" (left has 1 token, right has multiple)
        if len(left_toks) == 1 and len(right_toks) >= 2:
            suffix = right_toks[1:]
            return [" ".join(left_toks + suffix), " ".join(right_toks)]
        # Case C: "a fast / quick buck" (shared prefix on left, shared suffix on right)
        if len(left_toks) >= 2 and len(right_toks) >= 2:
            prefix = left_toks[:-1]
            suffix = right_toks[1:]
            return [" ".join(prefix + [left_toks[-1]] + suffix), " ".join(prefix + [right_toks[0]] + suffix)]
        return [left_raw, right_raw]

    # Fallback: split into standalone alternatives if multi-slash with spaces
    if " / " in cleaned:
        return [p.strip() for p in cleaned.split(" / ") if p.strip()]

    # Inline token slash like "similar/identical": expand token-level
    tokens = cleaned.split()
    variants = [""]
    for tok in tokens:
        opts = [p for p in tok.split("/") if p] if "/" in tok else [tok]
        variants = [f"{v} {o}".strip() for v in variants for o in opts]
        if len(variants) > 8:
            variants = variants[:8]
    return variants


def index_key(token: str) -> str:
    return token[:INDEX_PREFIX_LEN]


def extract_index_keywords(raw_text: str) -> List[str]:
    """Extract safe 3-char inverted-index keys that are guaranteed to appear in matches.

    Excludes irregular verbs, possessive/object/verb slots, stopwords, slash tokens,
    and hyphenated tokens so inverted-index prefiltering never drops valid inflected matches.
    """
    cleaned = normalize_text(raw_text)
    cleaned = re.sub(r"\(.*?\)", " ", cleaned)
    if "/" in cleaned:
        return []
    keys: List[str] = []
    for raw_tok in cleaned.split():
        if is_any_slot(raw_tok):
            continue
        tok_low = raw_tok.lower().strip(".,!?;:\"()[]{}")
        if tok_low in POSSESSIVE_PRONOUNS or tok_low in REFLEXIVE_PRONOUNS:
            continue
        if "-" in tok_low:
            continue
        t_clean = re.sub(r"[^\w'-]", "", tok_low)
        if len(t_clean) < 2:
            continue
        if t_clean in IRREGULAR_VERBS or t_clean in PREPOSITIONS_AND_ARTICLES:
            continue
        keys.append(index_key(t_clean))
    return keys


@functools.lru_cache(maxsize=32768)
def _build_single_variant_regex(variant: str) -> Optional[re.Pattern]:
    cleaned = normalize_text(variant)
    cleaned = re.sub(r"\(.*?\)", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return None

    tokens = cleaned.split()
    if not tokens:
        return None

    # Special literal-grade case: "A for effort"
    literal_grade_a = (
        len(tokens) >= 3
        and tokens[0] == "A"
        and tokens[1].lower() == "for"
        and tokens[2].lower() == "effort"
    )

    # Check placeholder specificity filter (same safety rule as PatternMatcher)
    has_placeholder = any(
        is_any_slot(t) and not (literal_grade_a and idx == 0)
        for idx, t in enumerate(tokens)
    )
    non_placeholder_tokens = [
        re.sub(r"[^\w'-]", "", t).lower()
        for idx, t in enumerate(tokens)
        if not (is_any_slot(t) and not (literal_grade_a and idx == 0))
    ]
    non_placeholder_tokens = [t for t in non_placeholder_tokens if t]

    if has_placeholder:
        if not non_placeholder_tokens:
            return None
        if all(t in PREPOSITIONS_AND_ARTICLES for t in non_placeholder_tokens):
            return None
        if len(non_placeholder_tokens) == 1 and non_placeholder_tokens[0] in TOO_COMMON_SINGLE_VERBS:
            return None

    # Special fixed idiom: "many a A"
    if len(tokens) == 3 and tokens[0].lower() == "many" and tokens[1].lower() == "a" and tokens[2] == "A":
        return re.compile(r"\bmany\s+a\s+[a-zA-Z]+(?:\s+[a-zA-Z]+){0,2}\b", re.IGNORECASE)

    # Strip leading/trailing object slots (e.g. "put off A" -> "put off", "A show up to B" -> "show up to")
    trimmed = list(tokens)
    while trimmed and is_object_slot(trimmed[0]) and not literal_grade_a:
        trimmed.pop(0)
    while trimmed and is_object_slot(trimmed[-1]):
        trimmed.pop()
    if not trimmed:
        return None

    # Detect separable 2-word phrasal verb: e.g. "put off" or "put A off"
    # Case 1: "put A off" (3 tokens: verb + object_slot + separable particle)
    if (
        len(trimmed) == 3
        and is_object_slot(trimmed[1])
        and re.sub(r"[^\w'-]", "", trimmed[2]).lower() in SEPARABLE_PARTICLES
    ):
        v_clean = re.sub(r"[^\w'-]", "", trimmed[0]).lower()
        p_clean = re.sub(r"[^\w'-]", "", trimmed[2]).lower()
        if v_clean and p_clean:
            v_rx = verb_to_regex(v_clean)
            regex_str = rf"\b{v_rx}{SEPARABLE_GAP_PATTERN}\s+{re.escape(p_clean)}\b"
            return re.compile(regex_str, re.IGNORECASE)

    # Case 2: "put off" (2 tokens: verb/word + separable particle)
    if (
        len(trimmed) == 2
        and not is_any_slot(trimmed[0])
        and re.sub(r"[^\w'-]", "", trimmed[1]).lower() in SEPARABLE_PARTICLES
    ):
        v_clean = re.sub(r"[^\w'-]", "", trimmed[0]).lower()
        p_clean = re.sub(r"[^\w'-]", "", trimmed[1]).lower()
        if v_clean and p_clean and v_clean not in PREPOSITIONS_AND_ARTICLES:
            v_rx = verb_to_regex(v_clean)
            regex_str = rf"\b{v_rx}{SEPARABLE_GAP_PATTERN}\s+{re.escape(p_clean)}\b"
            return re.compile(regex_str, re.IGNORECASE)

    pattern_parts: List[str] = []
    for i, token in enumerate(trimmed):
        t_upper = token.strip(".,!?;:\"()[]{}").upper()
        if literal_grade_a and i == 0:
            pattern_parts.append(r"a")
        elif is_possessive_slot(token) or token.lower().strip(".,!?;:\"()[]{}") in POSSESSIVE_PRONOUNS:
            pattern_parts.append(POSSESSIVE_PATTERN)
        elif is_reflexive_slot(token):
            pattern_parts.append(REFLEXIVE_PATTERN)
        elif is_object_slot(token):
            pattern_parts.append(NOUN_PHRASE_PATTERN)
        elif t_upper in ("V-ING", "V_ING"):
            pattern_parts.append(r"[a-zA-Z'-]+ing")
        elif t_upper in ("V-ED", "V_ED"):
            pattern_parts.append(r"[a-zA-Z'-]+(?:ed|en|t|d)")
        elif t_upper == "V":
            pattern_parts.append(r"[a-zA-Z'-]+")
        elif "/" in token:
            sub_parts = [re.escape(p) for p in token.split("/") if p]
            if sub_parts:
                pattern_parts.append(rf"(?:{'|'.join(sub_parts)})")
        else:
            token_clean = re.sub(r"[^\w'-]", "", token).lower()
            if not token_clean:
                continue
            if token_clean in IRREGULAR_VERBS:
                v_regex = IRREGULAR_VERBS[token_clean]
                if token_clean == "be":
                    pattern_parts.append(rf"(?:{v_regex}){OPTIONAL_ADVERB}")
                elif i == 0 and token_clean in DITRANSITIVE_VERBS and i + 1 < len(trimmed) and trimmed[i + 1].lower() in ("a", "an", "the"):
                    pattern_parts.append(rf"(?:{v_regex}){INDIRECT_OBJ_PRONOUN}")
                else:
                    pattern_parts.append(v_regex)
            elif i == 0:
                v_regex = verb_to_regex(token_clean)
                if token_clean in DITRANSITIVE_VERBS and i + 1 < len(trimmed) and trimmed[i + 1].lower() in ("a", "an", "the"):
                    pattern_parts.append(rf"(?:{v_regex}){INDIRECT_OBJ_PRONOUN}")
                else:
                    pattern_parts.append(v_regex)
            else:
                pattern_parts.append(content_token_to_regex(token_clean))

    if not pattern_parts:
        return None

    regex_str = r"\b" + r"(?:\s+|(?=[']))".join(pattern_parts) + r"\b"
    try:
        return re.compile(regex_str, re.IGNORECASE)
    except re.error:
        return re.compile(r"\b" + re.escape(cleaned.lower()) + r"\b", re.IGNORECASE)


@functools.lru_cache(maxsize=32768)
def build_expression_regex(word_or_idiom: str) -> Optional[re.Pattern]:
    """Compile a regex matching an expression (including slash variants, inflections, possessives)."""
    variants = expand_slash_variants(word_or_idiom)
    if not variants:
        return None
    if len(variants) == 1:
        return _build_single_variant_regex(variants[0])
    compiled = [_build_single_variant_regex(v) for v in variants]
    patterns = [rx.pattern for rx in compiled if rx is not None]
    if not patterns:
        return None
    return re.compile("|".join(f"(?:{p})" for p in patterns), re.IGNORECASE)


def phrase_matches_text(expression: str, text: str) -> bool:
    """Return True if `expression` appears in `text` (with inflection/possessive/slot support)."""
    if not expression or not text:
        return False
    rx = build_expression_regex(expression)
    if rx is None:
        return False
    return rx.search(normalize_text(text)) is not None


def canonical_phrase_key(raw: str) -> str:
    """Produce a canonical comparison key unifying slots, HTML entities, and possessives.

    Examples:
        "lose one&#x27;s cool" == "lose A's cool" == "lose your cool" -> "lose <poss> cool"
        "put A off" == "put off A" == "put off" -> "put off"
        "bear with somebody" == "bear with A" == "bear with" -> "bear with"
    """
    cleaned = normalize_text(raw)
    cleaned = re.sub(r"\(.*?\)", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return ""

    tokens = cleaned.split()
    literal_grade_a = (
        len(tokens) >= 3
        and tokens[0] == "A"
        and tokens[1].lower() == "for"
        and tokens[2].lower() == "effort"
    )

    out: List[str] = []
    for idx, tok in enumerate(tokens):
        if literal_grade_a and idx == 0:
            out.append("a")
            continue
        if is_possessive_slot(tok) or tok.lower().strip(".,!?;:\"()[]{}") in POSSESSIVE_PRONOUNS:
            out.append("<poss>")
            continue
        if is_reflexive_slot(tok) or tok.lower().strip(".,!?;:\"()[]{}") in REFLEXIVE_PRONOUNS:
            out.append("<refl>")
            continue
        if is_object_slot(tok) or is_verb_slot(tok):
            # Drop object/verb slots so "put A off", "put off A", "put off" unify cleanly
            continue
        t_clean = re.sub(r"[^\w'-]", "", tok).lower().strip("-")
        if t_clean:
            out.append(t_clean)
    return " ".join(out)
