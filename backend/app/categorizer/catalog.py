import re
from typing import Dict, List, Optional

from app.categorizer.money_movement import NON_SPEND_CATEGORIES, SET_ASIDE
from app.categorizer.types import INCOME_CATEGORIES

# Curated catalog of Indian merchant keywords mapped to standard categories
MERCHANT_CATEGORY_CATALOG: Dict[str, List[str]] = {
    "Food & Dining": [
        "swiggy", "zomato", "mcdonald", "kfc", "domino", "pizza", "burger",
        "starbuck", "blue tokai", "third wave", "chaayos", "chai point", "subway",
        "cafe", "restaurant", "bakery", "bake", "baker", "culinary", "kitchen", "bistro", "diner",
        "dhaba", "tea", "coffee", "barbeque", "biryani", "food", "mess", "hotel",
        "plate story", "erracci", "thomsun", "namemade", "d lite", "grill",
        "rice", "palace", "culinar", "iceburg", "sweet", "shawarma", "al taza"
    ],
    "Grocery": [
        "blinkit", "zepto", "instamart", "bigbasket", "dunzo", "bb daily",
        "nature's basket", "supermarket", "hypermarket", "mart", "grocery",
        "kirana", "provision", "spencer", "more retail", "dmart", "reliance fresh"
    ],
    "Shopping & E-Commerce": [
        "amazon", "flipkart", "myntra", "ajio", "meesho", "nykaa", "tata cliq",
        "ikea", "zara", "h&m", "uniqlo", "westside", "marks & spencer",
        "decathlon", "croma", "reliance digital", "vijay sales", "parviom",
        "bata", "lenskart", "gyftr", "retail", "garments", "fashion", "optics"
    ],
    "Travel & Commute": [
        "uber", "ola", "rapido", "blusmart", "yulu", "metro", "irctc",
        "makemytrip", "cleartrip", "goibibo", "easemytrip", "indigo",
        "air india", "spicejet", "vistara", "fastag", "toll", "cochin port",
        "tyre", "tire", "auto service", "garage"
    ],
    "Fuel": [
        "indian oil", "iocl", "bharat petroleum", "bpcl", "hindustan petroleum",
        "hpcl", "shell", "fuel", "petrol", "diesel", "cng"
    ],
    "Bills & Utilities": [
        "lic of", "bescom", "kseb", "tneb", "cesc", "tata power", "adani electricity",
        "jio", "airtel", "vodafone", "vi", "bsnl", "act fibernet", "tata play",
        "dishtv", "billdesk", "bbps", "electricity", "broadband", "water board"
    ],
    "Entertainment & Subscriptions": [
        "netflix", "spotify", "apple", "google play", "youtube", "hotstar",
        "disney", "prime video", "bookmyshow", "pvr", "inox", "cinepolis",
        "movie", "ticket", "cinema"
    ],
    "Health & Medical": [
        "apollo", "1mg", "tata 1mg", "pharmeasy", "netmeds", "medplus",
        "practo", "pharmacy", "chemist", "hospital", "clinic", "diagnostics"
    ],
    "Personal Care": [
        "salon", "saloon", "barber", "barbers", "haircut", "hair", "hairdresser", "beauty parlour", "beauty parlor", "spa"
    ],
    "Loans": [
        "loan", "emi", "repayment", "bajaj finance", "bajaj finserv",
        "hdbfs", "hdb financial", "tata capital", "muthoot", "manappuram",
        "cholamandalam", "shriram finance", "home loan", "car loan",
        "personal loan", "gold loan", "education loan", "kreditbee",
        "moneytap", "earlysalary", "fibe", "cashe", "navi loan", "navi",
        "idfc first loan", "hdfc loan", "icici loan", "sbi loan", "axis loan",
        "kotak loan", "fullerton", "iifl", "aditya birla finance",
        "piramal capital", "l&t finance", "hero fincorp", "creditvidya"
    ],
    "Gifts": ["gift", "gifts", "giftshop", "archies", "ferns n petals", "igp"],
    "Software & Tools": [
        "google cloud", "digitalocean", "github", "godaddy", "namecheap", "hostinger", "cloudflare"
    ],
    # Picked by hand; an empty list here would match every name
    "Family Support": ["family support"],
    "Donation": ["donation", "donations"],
    "Repayments": [
        "repayment", "settled", "paid you back", "repaid", "split settlement", "group settlement"
    ],
    "Rewards & Cashback": [
        "cashback", "reward points", "jewel", "cash back"
    ]
}

# Precompile regex with word-start boundary \b so 'starbuck' matches 'Starbucks'
COMPILED_CATALOG: Dict[str, re.Pattern] = {
    category: re.compile(r"\b(?:" + "|".join(re.escape(k) for k in keywords) + r")(?:'?s)?\b", re.IGNORECASE)
    for category, keywords in MERCHANT_CATEGORY_CATALOG.items()
}

CATEGORY_ALIASES: Dict[str, str] = {
    "repayment": "Repayments",
    "repayments": "Repayments",
    "dining": "Food & Dining",
    "food": "Food & Dining",
    "food & dining": "Food & Dining",
    "groceries": "Grocery",
    "grocery": "Grocery",
    "groceries & essentials": "Grocery",
    "shopping": "Shopping & E-Commerce",
    "shopping & e-commerce": "Shopping & E-Commerce",
    "travel": "Travel & Commute",
    "commute": "Travel & Commute",
    "travel & commute": "Travel & Commute",
    "fuel": "Fuel",
    "bills": "Bills & Utilities",
    "utilities": "Bills & Utilities",
    "bills & utilities": "Bills & Utilities",
    "entertainment": "Entertainment & Subscriptions",
    "subscriptions": "Entertainment & Subscriptions",
    "entertainment & subscriptions": "Entertainment & Subscriptions",
    "software": "Software & Tools",
    "software and tools": "Software & Tools",
    "health": "Health & Medical",
    "medical": "Health & Medical",
    "health & medical": "Health & Medical",
    "grooming": "Personal Care",
    "haircut": "Personal Care",
    "loan": "Loans",
    "loans": "Loans",
    "loans & emi": "Loans",
    "transfer": "Uncategorized",
    "transfers": "Uncategorized",
    "transfers & payments": "Uncategorized",
    "cashback": "Rewards & Cashback",
    "rewards": "Rewards & Cashback",
    "rewards & cashback": "Rewards & Cashback",
}

def normalize_category_name(category: Optional[str]) -> str:
    """
    Normalizes any category shorthand or alias to the canonical catalog category name.
    e.g. 'Dining' -> 'Food & Dining', 'Transfer' -> 'Transfers', 'Groceries' -> 'Groceries & Essentials'.
    """
    if not category or not category.strip():
        return "Uncategorized"
    
    clean = category.strip()
    if clean in all_categories():
        return clean

    clean_lower = clean.lower()
    if clean_lower in CATEGORY_ALIASES:
        return CATEGORY_ALIASES[clean_lower]

    for cat_name in all_categories():
        if clean_lower == cat_name.lower():
            return cat_name

    return clean

def all_categories() -> List[str]:
    names = list(MERCHANT_CATEGORY_CATALOG.keys()) + INCOME_CATEGORIES + list(NON_SPEND_CATEGORIES) + [SET_ASIDE]
    return list(dict.fromkeys(names))

def match_catalog_category(merchant: Optional[str]) -> Optional[str]:
    """
    Matches clean merchant name against curated keyword dictionary.
    Supports prefix root matching (e.g. 'starbuck' -> 'Starbucks').
    """
    if not merchant:
        return None
    for category, pattern in COMPILED_CATALOG.items():
        if pattern.search(merchant):
            return category
    return None
