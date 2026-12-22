import re


def normalize_mobile_number(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    value = value.strip()
    if not re.fullmatch(r"[+\d\s().-]+", value):
        raise ValueError("Enter a valid mobile number with country code")

    digits = re.sub(r"\D", "", value)
    explicitly_international = value.startswith("+")
    if digits.startswith("00") and len(digits) > 10:
        digits = digits[2:]
        explicitly_international = True

    if digits.startswith("91") and len(digits) == 12:
        local = digits[2:]
        if local[0] not in "6789":
            raise ValueError("Enter a valid Indian mobile number")
        return digits
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10:
        if digits[0] not in "6789":
            raise ValueError("Enter a valid Indian mobile number")
        return f"91{digits}"

    # For other countries accept only explicit international E.164-style input.
    # Country-specific numbering-plan checks require a provider/library database;
    # the gateway performs that final validation.
    if explicitly_international and 8 <= len(digits) <= 15 and digits[0] != "0":
        return digits
    raise ValueError("Enter a valid mobile number with country code, such as +91 96060 51732")


def normalize_indian_mobile(value: str | None) -> str | None:
    """Backward-compatible alias; values are now normalized internationally."""
    return normalize_mobile_number(value)
