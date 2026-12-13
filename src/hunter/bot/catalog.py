from __future__ import annotations

FALLBACK_COLLECTIONS: list[tuple[str, str]] = [
    ("plushpepe", "Plush Pepes"),
    ("durovscap", "Durov’s Caps"),
    ("durovsglasses", "Durov’s Glasses"),
    ("diamondring", "Diamond Rings"),
    ("signetring", "Signet Rings"),
    ("bondedring", "Bonded Rings"),
    ("heartlocket", "Heart Lockets"),
    ("luckylocket", "Lucky Lockets"),
    ("toybear", "Toy Bears"),
    ("madpumpkin", "Mad Pumpkins"),
    ("evileye", "Evil Eyes"),
    ("crystalball", "Crystal Balls"),
    ("genielamp", "Genie Lamps"),
    ("magicpotion", "Magic Potions"),
    ("eternalrose", "Eternal Roses"),
    ("sakuraflower", "Sakura Flowers"),
    ("freshsocks", "Fresh Socks"),
    ("bowtie", "Bow Ties"),
    ("tophat", "Top Hats"),
    ("swisswatch", "Swiss Watches"),
    ("moneypot", "Money Pots"),
    ("lolpop", "Lol Pops"),
    ("icecream", "Ice Creams"),
    ("snoopdogg", "Snoop Doggs"),
    ("khabibspapakha", "Khabib’s Papakhas"),
    ("heroichelmet", "Heroic Helmets"),
    ("nekohelmet", "Neko Helmets"),
    ("lightsword", "Light Swords"),
    ("spyagaric", "Spy Agarics"),
    ("vintagecigar", "Vintage Cigars"),
]

COLLECTION_LABELS = {slug: name for slug, name in FALLBACK_COLLECTIONS}


def collection_label(value: str) -> str:
    return COLLECTION_LABELS.get(value, value)
