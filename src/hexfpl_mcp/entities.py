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
    # Bare City/United are not identities, even if a provider uses that label.
    if q in {"city", "united", "سیتی", "یونایتد", "منچستر", "manchester"}:
        return set()
    # Numeric references must be explicitly supplied, not produced by stripping
    # punctuation (e.g. "-303" must not become club 303).
    raw = str(query).strip()
    if q.isdecimal():
        return {t["id"] for t in teams if raw.isascii() and raw.isdecimal()
                and raw == str(t["id"])}
    exact = {t["id"] for t in teams if q in keys(t)}
    targets = _CLUB_ALIASES.get(q, set())
    aliases = {t["id"] for t in teams if targets.intersection(keys(t))}
    # If two distinct identities conflict, fail closed instead of guessing.
    return exact | aliases


# A deliberately bounded seed dictionary. Add verified variants through tests.
# Full names are preferred where known; the catalog is always the authority.
_PLAYER_GROUPS = (
    (("Konsa", "Ezri Konsa", "Ezri Konsa Ngoyo"), ("کونسا", "ازری کونسا", "ازری کنسا", "کنسا")),
    (("Benjamin White", "Ben White"), ("بن وایت", "بنجامین وایت")),
    (("Erling Haaland", "Erling Braut Haaland"), ("ارلینگ هالند", "هالند", "هالاند", "ارلینگ هالاند")),
    (("Mohamed Salah", "Mohamed Salah Ghaly"), ("محمد صلاح", "صلاح")),
    (("Bukayo Saka",), ("بوکایو ساکا", "ساکا")),
    (("Bruno Fernandes", "Bruno Miguel Borges Fernandes", "Bruno Borges Fernandes"), ("برونو فرناندز", "برونو فرناندش")),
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

# Verified against current catalog names; aliases are curated, not provider IDs.
_PLAYER_GROUPS += (
    (("Bart Verbruggen",), ("بارت وربروخن", "وربروخن",)),
    (("Konstantinos Tzolakis",), ("کنستانتینوس تزولاکیس", "تزولاکیس",)),
    (("David Raya Martín",), ("داوید رایا", "رایا",)),
    (("James Trafford",), ("جیمز ترافورد", "ترافورد",)),
    (("Antonín Kinský",), ("آنتونین کینسکی", "کینسکی",)),
    (("Alisson Becker",), ("آلیسون بکر", "آلیسون",)),
    (("Caoimhín Kelleher",), ("کویمین کلهر", "کلهر",)),
    (("Robin Roefs",), ("رابین روفس", "روفس",)),
    (("Đorđe Petrović",), ("جورجه پتروویچ", "پتروویچ",)),
    (("Bernd Leno",), ("برند لنو", "لنو",)),
    (("Jordan Pickford",), ("جردن پیکفورد", "پیکفورد",)),
    (("Gianluigi Donnarumma",), ("جانلوئیجی دوناروما", "دوناروما",)),
    (("Zion Suzuki",), ("زایون سوزوکی", "سوزوکی",)),
    (("Emiliano Martínez Romero",), ("امیلیانو مارتینز", "امی مارتینز",)),
    (("Senne Lammens",), ("سنه لامنس", "لامنس",)),
    (("Dean Henderson",), ("دین هندرسون", "دین هندرسن",)),
    (("Robert Lynch Sánchez",), ("روبرت سانچز", "رابرت سانچز",)),
    (("Kepa Arrizabalaga Revuelta",), ("کپا آریزابالاگا", "کپا",)),
    (("Luka Vušković",), ("لوکا ووشکوویچ", "ووشکوویچ",)),
    (("Jan Paul van Hecke",), ("یان پل فن هکه", "فن هکه",)),
    (("James Hill",), ("جیمز هیل",)),
    (("Jayden Bogle",), ("جیدن بوگل", "بوگل",)),
    (("Kristoffer Ajer",), ("کریستوفر آیر", "آیر",)),
    (("Semi Ajayi",), ("سمی آجایی", "آجایی",)),
    (("James Justin",), ("جیمز جاستین", "جاستین",)),
    (("Lewis Hall",), ("لوئیس هال",)),
    (("Jeremy Jacquet",), ("ژرمی ژاکه", "ژاکه",)),
    (("Jarrad Branthwaite",), ("جراد برنتویت", "برنتویت",)),
    (("Joško Gvardiol",), ("یوشکو گواردیول", "گواردیول",)),
    (("Andrew Robertson",), ("اندرو رابرتسون", "اندی رابرتسون",)),
    (("Ronald Araujo",), ("رونالد آرائوخو", "آرائوخو",)),
    (("Michael Kayode",), ("مایکل کایوده", "کایوده",)),
    (("Murillo Costa dos Santos",), ("موریلو", "موریلو کاستا",)),
    (("James Tarkowski",), ("جیمز تارکوفسکی", "تارکوفسکی",)),
    (("Marc Guéhi",), ("مارک گهی", "مارک گوئهی",)),
    (("Nordi Mukiele",), ("نوردی موکیله", "موکیله",)),
    (("Trai Hume",), ("تری هیوم", "هیوم",)),
    (("Vitalii Mykolenko",), ("ویتالی میکولنکو", "میکولنکو",)),
    (("Ferdi Kadıoğlu",), ("فردی کادی‌اوغلو", "کادی اوغلو",)),
    (("Adrien Truffert",), ("آدرین تروفرت", "تروفرت",)),
    (("Timothy Castagne",), ("تیموتی کاستانیه", "کاستانیه",)),
    (("Neco Williams",), ("نکو ویلیامز",)),
    (("Lewis Dunk",), ("لوئیس دانک", "دانک",)),
    (("Antonee Robinson",), ("آنتونی رابینسون", "آنتونی رابینسن",)),
    (("Calvin Bassey",), ("کالوین بسی", "بسی",)),
    (("Pascal Groß",), ("پاسکال گروس", "گروس",)),
    (("Marcus Tavernier",), ("مارکوس تاورنیر", "تاورنیر",)),
    (("Florian Wirtz",), ("فلوریان ویرتس", "ویرتس",)),
    (("Harvey Barnes",), ("هاروی بارنز", "بارنز",)),
    (("Jack Rudoni",), ("جک رودونی", "رودونی",)),
    (("Kiernan Dewsbury-Hall",), ("کیرنان دوزبری هال", "دوزبری هال",)),
    (("Mohamed Belloumi",), ("محمد بلومی", "بلومی",)),
    (("Morgan Gibbs-White",), ("مورگان گیبس وایت", "گیبس وایت",)),
    (("Keane Lewis-Potter",), ("کین لوئیس پاتر", "لوئیس پاتر",)),
    (("Pedro Lomba Neto",), ("پدرو نتو", "پدرو نِتو",)),
    (("Matheus Santos Carneiro da Cunha",), ("ماتئوس کونیا", "ماتئوس کونها",)),
    (("Declan Rice",), ("دکلان رایس", "رایس",)),
    (("Martin Ødegaard",), ("مارتین اودگارد", "اودگارد",)),
    (("Kevin Schade",), ("کوین شاده", "شاده",)),
    (("Rayan Cherki",), ("رایان شرکی", "شرکی",)),
    (("Dango Ouattara",), ("دانگو واتارا", "دانگو اواتارا",)),
    (("Yasin Ayari",), ("یاسین عیاری", "یاسین آیاری",)),
    (("Bryan Mbeumo",), ("برایان امبومو", "امبومو",)),
    (("Dominik Szoboszlai",), ("دومینیک سوبوسلای", "سوبوسلای",)),
    (("John McGinn",), ("جان مک‌گین", "مک گین",)),
    (("Ethan Ampadu",), ("ایتن آمپادو", "آمپادو",)),
    (("Noah Okafor",), ("نوآ اوکافور", "اوکافور",)),
    (("Julio Enciso",), ("خولیو انسیسو", "انسیسو",)),
    (("Iliman Ndiaye",), ("ایلیمان اندیایه", "ایلیمان ندایه",)),
    (("Daichi Kamada",), ("دایچی کامادا", "کامادا",)),
    (("Alex Iwobi",), ("الکس ایووبی", "ایووبی",)),
    (("Justin Kluivert",), ("جاستین کلایورت", "جاستین کلویورت",)),
    (("Francisco Evanilson de Lima Barbosa",), ("اوانیلسون", "اوانیلسن",)),
    (("Thierno Barry",), ("تیرنو بری", "تیرنو باری",)),
    (("Alexander Isak",), ("الکساندر ایساک", "ایساک",)),
    (("Oli McBurnie",), ("اولی مک‌برنی", "مک برنی",)),
    (("Nicolas Jackson",), ("نیکولاس جکسون", "نیکلاس جکسون",)),
    (("Kai Havertz",), ("کای هاورتس", "هاورتس",)),
    (("Charalampos Kostoulas",), ("خارالامپوس کوستولاس", "کوستولاس",)),
    (("Jørgen Strand Larsen",), ("یورگن استراند لارسن", "استراند لارسن",)),
    (("Rodrigo Muniz Carvalho",), ("رودریگو مونیز", "مونیز",)),
    (("Wilson Isidor",), ("ویلسون ایسیدور", "ایسیدور",)),
    (("Liam Delap",), ("لیام دلاپ", "دلاپ",)),
    (("Omar Marmoush",), ("عمر مرموش", "مرموش",)),
    (("Dominic Solanke-Mitchell",), ("دومینیک سولانکه", "سولانکه",)),
    (("Brian Brobbey",), ("برایان بروبی", "بروبی",)),
    (("William Osula",), ("ویلیام اوسولا", "اوسولا",)),
    (("Emmanuel Emegha",), ("امانوئل امگا",)),
    (("Yoane Wissa",), ("یوان ویسا", "ویسا",)),
    (("Jean-Philippe Mateta",), ("ژان فیلیپ ماتتا", "ماتتا",)),
    (("Igor Jesus Maciel da Cruz",), ("ایگور ژسوس", "ایگور ژسوز",)),
    (("Georginio Rutter",), ("ژورژینیو روتر", "ژورژینیو راتر",)),
    (("Taiwo Awoniyi",), ("تایوو آوونیی", "آوونیی",)),
    (("Callum Wilson",), ("کالوم ویلسون", "کالوم ویلسن",)),
    (("Eddie Nketiah",), ("ادی انکتیا", "انکتیا",)),
    (("Joshua Zirkzee",), ("جاشوا زیرکزی", "زیرکزی",)),
    (("Danny Welbeck",), ("دنی ولبک", "ولبک",)),
    (("Chris Wood",), ("کریس وود",)),
    (("Ellis Simms",), ("الیس سیمز",)),
)

_PLAYER_ALIASES = _alias_index(_PLAYER_GROUPS)


def player_alias_match(query, player):
    """Match only an exact curated alias against current catalog names."""
    targets = _PLAYER_ALIASES.get(query, set())
    # Never attach a person's alias to another player's recycled short name.
    # Registry targets are full names; short targets may still be search keys.
    full = normalized(player["full_name"])
    return bool(full and " " in full and full in targets)


def player_name_rank(query, player):
    """Exact catalog name, verified full-name alias, then discovery-only partial."""
    if query in {normalized(player["name"]), normalized(player["full_name"])}:
        return 0
    if player_alias_match(query, player):
        return 1
    return 2
