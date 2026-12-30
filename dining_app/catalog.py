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
