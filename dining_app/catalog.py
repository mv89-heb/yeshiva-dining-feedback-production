"""Master dish catalog seed data and low-rating quick reason tags."""

# Each entry: (slug, hebrew_name, english_name, diet_type)
# diet_type is one of: "meat", "dairy", "parve"
DISH_CATALOG_SEED = [
    ("thai-meat-noodles", "בשר עם נודלס בסגנון תאילנדי", "Thai-style meat with noodles", "meat"),
    ("sweet-chili-shnitzel", "שניצלונים ברוטב צ'ילי מתוק", "Chicken schnitzel bites in sweet chili sauce", "meat"),
    ("sweet-sour-chicken", "רצועות חזה עוף ברוטב חמוץ מתוק", "Chicken breast strips in sweet and sour sauce", "meat"),
    ("chicken-mushrooms", "רצועות חזה עוף מוקפצות עם פטריות", "Stir-fried chicken breast strips with mushrooms", "meat"),
    ("chicken-onion", "חזה עוף עם בצל", "Chicken breast with onion", "meat"),
    ("bbq-chicken", "חזה עוף ברוטב ברביקיו", "Chicken breast in barbecue sauce", "meat"),
    ("turkey-mushroom", "חזה הודו ברוטב פטריות", "Turkey breast in mushroom sauce", "meat"),
    ("sliced-meat-sauces", "גושי בשר בחיתוך של הטבחים עם רטבים", "Chef-cut meat pieces with sauces", "meat"),
    ("bolognese", "בולונז", "Bolognese", "meat"),
    ("hamburger", "המבורגר", "Hamburger", "meat"),
    ("schnitzel", "שניצלים", "Schnitzel", "meat"),
    ("chicken-on-bone", "עוף עם עצם ברוטב", "Bone-in chicken in sauce", "meat"),
    ("shawarma", "שווארמה", "Shawarma", "meat"),
    ("beef-goulash", "גולאש בשר", "Beef goulash", "meat"),
    ("deli", "דלי", "Deli", "meat"),
    ("chinese-chicken", "רצועות עוף מוקפצות בסגנון סיני", "Chinese-style stir-fried chicken strips", "meat"),
    ("meat-focaccia", "פוקצ'ה עם בשר", "Focaccia with meat", "meat"),
    ("grilled-pargit", "פרגית בגריל", "Grilled pargit (boneless chicken thigh)", "meat"),
    ("shnitzel-bites", "שניצלונים", "Chicken schnitzel bites", "meat"),
    ("roast-beef-mushroom", "צלי בשר ברוטב פטריות", "Roast beef in mushroom sauce", "meat"),
    ("cholent", "צ'ולנט", "Cholent", "meat"),
    ("deli-roll", "דלי רול", "Deli roll", "meat"),
    ("kube", "קובה", "Kubeh", "meat"),
    ("chicken-lettuce-salad", "סלט חסה ועוף", "Chicken and lettuce salad", "meat"),
    ("potato-kugel", "קוגל תפוחי אדמה", "Potato kugel", "parve"),
    ("meat-borekas", "בורקס בשר", "Meat bourekas", "meat"),
    ("pizza", "פיצה", "Pizza", "dairy"),
    ("pasta-sauces", "פסטה ורטבים", "Pasta with choice of sauces", "dairy"),
    ("falafel", "פלאפל", "Falafel", "parve"),
    ("lasagna", "לזניה", "Lasagna", "dairy"),
    ("salmon", "סלמון", "Salmon", "parve"),
    ("eggroll", "אגרול", "Egg roll", "parve"),
    ("fish-chips", "פיש אנד צ'יפס", "Fish and chips", "parve"),
    ("grilled-cheese", "גריל טוסט", "Grilled cheese toastie", "dairy"),
    ("pizza-pockets", "כיס פיצה", "Pizza pockets", "dairy"),
    ("baked-ziti", "בייקד זיטי", "Baked ziti", "dairy"),
    ("ravioli", "רביולי", "Ravioli", "dairy"),
    ("sushi-bowl", "סושי פתוח", "Sushi bowl", "parve"),
]

# Legacy 3-tuple format retained for backward compatibility with existing tests/callers.
MENU_DISHES = [[slug, he, en] for slug, he, en, _diet in DISH_CATALOG_SEED]

# Legacy Hebrew spelling corrections applied safely during migration if untouched.
LEGACY_TYPO_FIXES = {
    "thai-meat-noodles": ("בשר עם נודלס בסגנון תיאלנדי", "בשר עם נודלס בסגנון תאילנדי"),
    "sweet-chili-shnitzel": ("שניצלונים ברוטב צילי מתוק", "שניצלונים ברוטב צ'ילי מתוק"),
    "bolognese": ("בלונז", "בולונז"),
}

DIET_TYPES = {
    "meat": ("Meat", "בשרי"),
    "dairy": ("Dairy", "חלבי"),
    "parve": ("Parve", "פרווה"),
}

# Optional extra dish tags rendered as compact colored pills and filter chips.
DISH_EXTRA_TAGS = [
    ("vegetarian", "Vegetarian", "צמחוני"),
    ("gluten_free", "Gluten-free", "ללא גלוטן"),
    ("spicy", "Spicy", "פיקנטי"),
    ("new", "New", "חדש"),
]

DISH_EXTRA_TAG_MAP = {code: (en, he) for code, en, he in DISH_EXTRA_TAGS}

DEFAULT_DISH_TAGS = {
    "potato-kugel": "vegetarian,gluten_free",
    "pizza": "vegetarian",
    "pasta-sauces": "vegetarian",
    "falafel": "vegetarian",
    "lasagna": "vegetarian",
    "salmon": "gluten_free",
    "eggroll": "vegetarian",
    "grilled-cheese": "vegetarian",
    "pizza-pockets": "vegetarian",
    "baked-ziti": "vegetarian",
    "ravioli": "vegetarian",
    "grilled-pargit": "gluten_free",
    "chicken-lettuce-salad": "gluten_free",
}

DEFAULT_MENU_TEMPLATES = [
    ("ארוחת צהריים בשרית", "schnitzel,shawarma,grilled-pargit,beef-goulash", "120m"),
    ("ארוחת ערב חלבית", "pizza,pasta-sauces,lasagna,ravioli", "120m"),
    ("תפריט פרווה ודגים", "salmon,falafel,fish-chips,potato-kugel", "120m"),
]

# Student-friendly quick filter groups (more intuitive than raw diet types alone).
DISH_GROUPS = [
    ("chicken", "Chicken & Schnitzel", "עוף ושניצל"),
    ("beef", "Beef & Meat", "בשר"),
    ("dairy", "Dairy & Pasta", "חלבי"),
    ("parve", "Fish & Parve", "דגים ופרווה"),
]

CHICKEN_SLUGS = {
    "sweet-chili-shnitzel",
    "sweet-sour-chicken",
    "chicken-mushrooms",
    "chicken-onion",
    "bbq-chicken",
    "turkey-mushroom",
    "schnitzel",
    "chicken-on-bone",
    "chinese-chicken",
    "grilled-pargit",
    "shnitzel-bites",
    "chicken-lettuce-salad",
}

# Extra Hebrew/English search keywords so forgiving search finds dishes effortlessly.
DISH_SEARCH_ALIASES = {
    "thai-meat-noodles": "תיאלנדי נודלס אטריות מוקפץ noodles",
    "sweet-chili-shnitzel": "צילי שניצל עוף chicken schnitzel",
    "sweet-sour-chicken": "עוף חמוץ מתוק חזה chicken",
    "chicken-mushrooms": "עוף פטריות מוקפץ chicken",
    "chicken-onion": "עוף בצל חזה chicken",
    "bbq-chicken": "עוף ברביקיו על האש bbq chicken",
    "turkey-mushroom": "הודו פטריות עוף turkey",
    "sliced-meat-sauces": "בשר בקר רוטב beef meat",
    "bolognese": "בלונז פסטה בשר pasta beef",
    "hamburger": "בורגר קציצה בשר burger",
    "schnitzel": "שניצל עוף מטוגן chicken",
    "chicken-on-bone": "עוף כרעיים שוקיים chicken",
    "shawarma": "שוורמה בשר פיתה לאפה meat",
    "beef-goulash": "גולש תבשיל בשר בקר beef",
    "deli": "נקניק פסטרמה בשר sandwich",
    "chinese-chicken": "עוף סיני מוקפץ chicken",
    "meat-focaccia": "פוקצה מאפה בשר bread meat",
    "grilled-pargit": "פרגיות עוף על האש גריל chicken",
    "shnitzel-bites": "שניצל נאגטס עוף chicken nuggets",
    "roast-beef-mushroom": "צלי בקר בשר פטריות beef",
    "cholent": "צולנט חמין בשר שבת",
    "deli-roll": "רול נקניק בשר בצק",
    "kube": "קובה מרק בשר",
    "chicken-lettuce-salad": "סלט עוף ירקות בריא salad chicken",
    "potato-kugel": "קוגל תפוח אדמה תפוא פשטידה",
    "meat-borekas": "בורקס בשר מאפה",
    "pizza": "פיצה גבינה חלבי cheese",
    "pasta-sauces": "פסטה שמנת עגבניות רוזה חלבי",
    "falafel": "פלאפל כדורים פיתה פרווה",
    "lasagna": "לזניה פסטה גבינה חלבי",
    "salmon": "דג סלמון דגים פרווה fish",
    "eggroll": "אגרול אסייתי מטוגן פרווה",
    "fish-chips": "דג דגים ציפס מטוגן פרווה fish",
    "grilled-cheese": "טוסט גבינה חלבי toast",
    "pizza-pockets": "פיצה מאפה חלבי גבינה",
    "baked-ziti": "פסטה זיטי אפוי גבינה חלבי",
    "ravioli": "רביולי פסטה גבינה חלבי",
    "sushi-bowl": "סושי דג אורז פרווה fish bowl",
}


def dish_group_for(slug, diet_type="meat"):
    if diet_type == "dairy":
        return "dairy"
    if diet_type == "parve":
        return "parve"
    if slug in CHICKEN_SLUGS:
        return "chicken"
    return "beef"


def dish_search_text(slug, he_name, en_name):
    aliases = DISH_SEARCH_ALIASES.get(slug, "")
    return f"{he_name} {en_name} {aliases}".lower()

DISH_ICONS = {
    "thai-meat-noodles": "🍜",
    "sweet-chili-shnitzel": "🍗",
    "sweet-sour-chicken": "🥡",
    "chicken-mushrooms": "🍄",
    "chicken-onion": "🍗",
    "bbq-chicken": "🍖",
    "turkey-mushroom": "🦃",
    "sliced-meat-sauces": "🥩",
    "bolognese": "🍝",
    "hamburger": "🍔",
    "schnitzel": "🍗",
    "chicken-on-bone": "🍗",
    "shawarma": "🥙",
    "beef-goulash": "🍲",
    "deli": "🥪",
    "chinese-chicken": "🥢",
    "meat-focaccia": "🫓",
    "grilled-pargit": "🔥",
    "shnitzel-bites": "🍗",
    "roast-beef-mushroom": "🥩",
    "cholent": "🍲",
    "deli-roll": "🥐",
    "kube": "🥟",
    "chicken-lettuce-salad": "🥗",
    "potato-kugel": "🥧",
    "meat-borekas": "🥟",
    "pizza": "🍕",
    "pasta-sauces": "🍝",
    "falafel": "🧆",
    "lasagna": "🧀",
    "salmon": "🐟",
    "eggroll": "🥢",
    "fish-chips": "🍟",
    "grilled-cheese": "🧀",
    "pizza-pockets": "🍕",
    "baked-ziti": "🍝",
    "ravioli": "🥟",
    "sushi-bowl": "🍣",
}

DIET_DEFAULT_ICONS = {
    "meat": "🥩",
    "dairy": "🧀",
    "parve": "🥗",
}


def dish_icon_for(slug, diet_type="meat"):
    return DISH_ICONS.get(slug) or DIET_DEFAULT_ICONS.get(diet_type, "🍽️")

# Quick one-tap reason tags offered when a student rates a dish 1 or 2 stars.
DISH_REASON_TAGS = [
    ("cold", "Too cold", "קר מדי"),
    ("seasoning", "Too salty / bland", "מלוח / תפל מדי"),
    ("dry", "Dry / overcooked", "יבש / מבושל מדי"),
    ("small_portion", "Small portion", "מנה קטנה"),
    ("not_fresh", "Not fresh", "לא טרי"),
]

DISH_REASON_MAP = {code: (en, he) for code, en, he in DISH_REASON_TAGS}
