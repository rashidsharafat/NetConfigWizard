"""Utility helpers for NetConfigWizard.

This module contains all of the input validation routines and small
interactive helpers used by the main CLI code.  Placing them in a
separate module keeps the core class implementation cleaner and makes
unit testing easier in the future.
"""

import ipaddress
import re


def _valid_vlan(vid: str) -> bool:
    try:
        v = int(vid)
    except ValueError:
        return False
    return 1 <= v <= 4094


def _valid_priv(priv: str) -> bool:
    try:
        p = int(priv)
    except ValueError:
        return False
    return 0 <= p <= 15


def _valid_ip(addr: str) -> bool:
    try:
        ipaddress.ip_address(addr)
        return True
    except Exception:
        return False


def _valid_mask(mask: str) -> bool:
    try:
        ipaddress.ip_address(mask)
        return True
    except Exception:
        return False


def _valid_hostname(name: str) -> bool:
    # Cisco hostnames: alphanumeric and hyphens, cannot start/end with
    # a hyphen, max length 63.  Parentheses, spaces, etc. will lead to
    # prompt regex issues.
    if not name or len(name) > 63:
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9\-]{0,62})", name))


def _valid_domain(dom: str) -> bool:
    # loose check: letters, digits, hyphens, dots; cannot start/end with
    # hyphen or dot, and no consecutive dots.
    if not dom or len(dom) > 253:
        return False
    if dom.startswith((".", "-")) or dom.endswith((".", "-")):
        return False
    if ".." in dom:
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9\-\.]{0,252})", dom))


def _ask_yes_no(prompt: str, default: bool | None = None) -> bool:
    """Prompt for a yes/no answer until the user provides one.

    ``prompt`` is printed exactly as given (no trailing space added).
    If ``default`` is True or False, pressing Enter returns that value.
    If ``default`` is None the user must type y/n explicitly.

    Returns ``True`` for a yes answer and ``False`` for a no answer.
    """
    while True:
        ans = input(prompt).strip().lower()
        if not ans and default is not None:
            return default
        if ans in ("y", "yes"):
            return True
        if ans in ("n", "no", "0"):
            return False
        print("Please answer y or n.")
