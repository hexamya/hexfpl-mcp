"""Conservative multilingual aliases for current-season catalog resolution.

Aliases map to names, never to season-specific IDs or player clubs. Missing
or ambiguous aliases must not silently select a different entity.
"""
import unicodedata

_PERSIAN = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ۀ": "ه", "ة": "ه", "\u200c": " ", "\u200d": " ", "ـ": ""})


def normalized(value):
    decomposed = unicodedata.normalize("NFKD", str(value or "").casefold().translate(_PERSIAN))
    return " ".join("".join(c if c.isalnum() else " " for c in decomposed
                            if not unicodedata.combining(c)).split())


# Canonical catalog names or short codes, not numeric IDs. An alias only
# resolves if its target is present in the current FPL catalog.
_CLUB_GROUPS = (
    (("Arsenal", "ARS"), ("آرسنال", "ارسنال", "the gunners")),
    (("Aston Villa", "AVL"), ("استون ویلا", "آستون ویلا", "ویلا", "villa")),
    (("Bournemouth", "BOU"), ("بورنموث", "بورنموث اف سی")),
    (("Brentford", "BRE"), ("برنتفورد", "برنت فورد")),
    (("Brighton", "Brighton and Hove Albion", "BHA"), ("برایتون", "برایتون اند هوو آلبیون")),
    (("Chelsea", "CHE"), ("چلسی",)),
    (("Coventry", "Coventry City", "COV"), ("کاونتری", "کاونتری سیتی", "کوونتری", "کوونتری سیتی")),
    (("Crystal Palace", "CRY"), ("کریستال پالاس", "کریستال پلاس", "پالاس")),
    (("Everton", "EVE"), ("اورتون", "اِورتون")),
    (("Fulham", "FUL"), ("فولام", "فولهام")),
    (("Hull City", "Hull", "HUL"), ("هال سیتی", "هال", "هال‌سیتی", "هال سیتی اف سی", "hull city afc")),
    (("Ipswich", "Ipswich Town", "IPS"), ("ایپسویچ", "ایپسویچ تاون")),
    (("Leeds", "Leeds United", "LEE"), ("لیدز", "لیدز یونایتد")),
    (("Liverpool", "LIV"), ("لیورپول",)),
    (("Man City", "Manchester City", "MCI"), ("منچستر سیتی", "منچسترسیتی", "من سیتی", "من‌سیتی", "mancity")),
    (("Man Utd", "Manchester United", "MUN"), ("منچستر یونایتد", "منچستریونایتد", "من یونایتد", "منچستر یونایتد اف سی", "man united", "man utd")),
    (("Newcastle", "Newcastle United", "NEW"), ("نیوکاسل", "نیوکاسل یونایتد")),
    (("Nott'm Forest", "Nottingham Forest", "NFO"), ("ناتینگهام فارست", "ناتینگهام", "ناتینگهام فورست", "فارست")),
    (("Spurs", "Tottenham", "Tottenham Hotspur", "TOT"), ("تاتنهام", "تاتنهام هاتسپر", "اسپرز")),
    (("Sunderland", "SUN"), ("ساندرلند", "ساندرلاند")),
    (("West Ham", "West Ham United", "WHU"), ("وست هم", "وستهام", "وستهم")),
    (("Wolves", "Wolverhampton Wanderers", "WOL"), ("ولوز", "ولورهمپتون", "ولورهمپتن")),
    (("Burnley", "BUR"), ("برنلی",)),
    (("Leicester", "Leicester City", "LEI"), ("لستر", "لسترسیتی", "لستر سیتی")),
    (("Southampton", "SOU"), ("ساوتهمپتون", "ساوتهمپتن")),
    (("Sheffield Utd", "Sheffield United", "SHU"), ("شفیلد یونایتد",)),
    (("Luton", "Luton Town", "LUT"), ("لوتون", "لوتون تاون")),
)


def _alias_index(groups):
    index = {}
    for targets, aliases in groups:
        keys = {normalized(x) for x in targets}
        for alias in (*targets, *aliases):
            index.setdefault(normalized(alias), set()).update(keys)
    return index


_CLUB_ALIASES = _alias_index(_CLUB_GROUPS)


def club_candidates(teams, query):
    """Exact catalog names first; then exact curated aliases; never fuzzy-select."""
    q = normalized(query)
    if not q:
        return set()
    def keys(t):
        return {normalized(t["id"]), normalized(t.get("name")), normalized(t.get("short_name"))}
    exact = {t["id"] for t in teams if q in keys(t)}
    if exact:
        return exact
    targets = _CLUB_ALIASES.get(q, set())
    # Bare City/United are not identities. Return all plausible current clubs
    # only to indicate ambiguity (a single candidate still must not auto-resolve).
    if q in {"city", "united", "سیتی", "یونایتد", "منچستر", "manchester"}:
        return set()
    return {t["id"] for t in teams if targets.intersection(keys(t))}


# A deliberately bounded seed dictionary. Add verified variants through tests.
# Full names are preferred where known; the catalog is always the authority.
_PLAYER_GROUPS = (
    (("Konsa", "Ezri Konsa", "Ezri Konsa Ngoyo"), ("کونسا", "ازری کونسا", "ازری کنسا", "کنسا")),
    (("Benjamin White", "Ben White"), ("بن وایت", "بنجامین وایت")),
    (("Erling Haaland", "Erling Braut Haaland"), ("ارلینگ هالند", "هالند", "هالاند", "ارلینگ هالاند")),
    (("Mohamed Salah", "Mohamed Salah Ghaly"), ("محمد صلاح", "صلاح")),
    (("Bukayo Saka",), ("بوکایو ساکا", "ساکا")),
    (("Bruno Fernandes", "Bruno Miguel Borges Fernandes"), ("برونو فرناندز", "برونو فرناندش")),
    (("Viktor Gyökeres",), ("ویکتور گیوکرس", "گیوکرس", "یوکرس", "ویکتور یوکرس")),
    (("Gabriel dos Santos Magalhães", "Gabriel Magalhães"), ("گابریل ماگالائش", "گابریل ماگالایس", "گابریل ماگالاش")),
    (("Jurriën Timber",), ("یورین تیمبر", "یورین تیمبر", "تیمبر")),
    (("Riccardo Calafiori",), ("ریکاردو کالافیوری", "کالافیوری")),
    (("William Saliba",), ("ویلیام سالیبا", "سالیبا")),
    (("Cole Palmer",), ("کول پالمر", "پالمر")),
    (("Virgil van Dijk",), ("ویرجیل فن دایک", "فن دایک", "فندایک", "ون دایک")),
    (("Morgan Rogers",), ("مورگان راجرز",)),
    (("Igor Thiago", "Igor Thiago Nascimento Rodrigues"), ("ایگور تیاگو", "ایگور تیاگو ناسیمنتو")),
    (("João Pedro", "João Pedro Junqueira de Jesus"), ("ژوائو پدرو", "ژائو پدرو", "ژائو پدرو")),
    (("Dominic Calvert-Lewin",), ("دومینیک کالورت لوین", "کالورت لوین", "کالورت لوین")),
    (("Maxim De Cuyper", "Maxim De Cuyper"), ("ماکسیم دی کویپر", "دی کویپر", "ده کویپر")),
    (("Tarik Muharemović",), ("طارق محارموویچ", "تاریک محارموویچ")),
)

_PLAYER_ALIASES = _alias_index(_PLAYER_GROUPS)


def player_alias_match(query, player):
    """Match only an exact curated alias against current catalog names."""
    targets = _PLAYER_ALIASES.get(query, set())
    return bool(targets.intersection({normalized(player["name"]), normalized(player["full_name"])}))
