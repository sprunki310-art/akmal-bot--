"""Работа с картинками: base64 → bytes."""

import base64
import binascii


def b64_to_bytes(b64_string):
    if not b64_string:
        return None
    if "," in b64_string and b64_string.strip().startswith("data:"):
        b64_string = b64_string.split(",", 1)[1]
    try:
        return base64.b64decode(b64_string)
    except (binascii.Error, ValueError):
        return None
