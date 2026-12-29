import re

from publicsuffixlist import PublicSuffixList

SUFFIXES = PublicSuffixList(accept_unknown=False, only_icann=True)
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}")


def publisher(host: str) -> str | None:
    if not HOST.fullmatch(host) or len(host) > 253:
        return None
    return SUFFIXES.privatesuffix(host)
