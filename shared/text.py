# shared/text.py
# Small text helpers shared by all sites.


def normalize(text: str) -> str:
    """One form for exact comparison: lower case, one kind of apostrophe, no outer spaces.
    "Солом’янський " == "солом'янський"."""
    for sign in ("’", "ʼ", "`"):
        text = text.replace(sign, "'")
    return text.strip().lower()
