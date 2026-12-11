"""ISO 4217 currencies seeded into ``core.currency``: code, name, symbol, minor units, active.

Active from the start: the currencies Fortunex sells, buys and keeps books in (USD; the entities'
HKD, AED and BDT; buyers' EUR, GBP, CAD, MXN, CLP; sourcing INR and CNY). The others are present
but inactive; an administrator switches one on when a party needs it.
"""

CURRENCIES: tuple[tuple[str, str, str, int, bool], ...] = (
    ("USD", "US dollar", "$", 2, True),
    ("EUR", "Euro", "€", 2, True),
    ("GBP", "Pound sterling", "£", 2, True),
    ("HKD", "Hong Kong dollar", "HK$", 2, True),
    ("AED", "UAE dirham", "AED", 2, True),
    ("BDT", "Bangladeshi taka", "৳", 2, True),
    ("INR", "Indian rupee", "₹", 2, True),
    ("CNY", "Chinese yuan", "¥", 2, True),
    ("CAD", "Canadian dollar", "CA$", 2, True),
    ("MXN", "Mexican peso", "MX$", 2, True),
    ("CLP", "Chilean peso", "CLP$", 0, True),
    ("AUD", "Australian dollar", "A$", 2, False),
    ("BRL", "Brazilian real", "R$", 2, False),
    ("CHF", "Swiss franc", "CHF", 2, False),
    ("COP", "Colombian peso", "COL$", 2, False),
    ("EGP", "Egyptian pound", "E£", 2, False),
    ("ETB", "Ethiopian birr", "Br", 2, False),
    ("IDR", "Indonesian rupiah", "Rp", 2, False),
    ("JPY", "Japanese yen", "¥", 0, False),
    ("KHR", "Cambodian riel", "៛", 2, False),
    ("KRW", "South Korean won", "₩", 0, False),
    ("LKR", "Sri Lankan rupee", "Rs", 2, False),
    ("MMK", "Myanmar kyat", "K", 2, False),
    ("MYR", "Malaysian ringgit", "RM", 2, False),
    ("PEN", "Peruvian sol", "S/", 2, False),
    ("PKR", "Pakistani rupee", "Rs", 2, False),
    ("SAR", "Saudi riyal", "SAR", 2, False),
    ("SGD", "Singapore dollar", "S$", 2, False),
    ("THB", "Thai baht", "฿", 2, False),
    ("TRY", "Turkish lira", "₺", 2, False),
    ("VND", "Vietnamese dong", "₫", 0, False),
    ("ZAR", "South African rand", "R", 2, False),
)
