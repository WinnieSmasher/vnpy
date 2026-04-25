from __future__ import annotations

from vnpy.trader.constant import Exchange


_ALIASES: dict[str, str] = {
    "SSE": "SH",
    "SHSE": "SH",
    "XSHG": "SH",
    "SH": "SH",
    "SZSE": "SZ",
    "XSHE": "SZ",
    "SZ": "SZ",
}


def normalize_symbol(symbol: str) -> str:
    """Normalize common A-share symbols to 000001.SZ style."""
    raw = symbol.strip().upper()
    if "." in raw:
        code, suffix = raw.split(".", 1)
        market = _ALIASES.get(suffix, suffix)
    else:
        code = raw
        if code.startswith(("5", "6", "9")):
            market = "SH"
        elif code.startswith(("0", "1", "2", "3")):
            market = "SZ"
        else:
            raise ValueError(f"Unsupported A-share code: {symbol}")

    if market not in {"SH", "SZ"}:
        raise ValueError(f"Only SH/SZ A-shares are supported in v1: {symbol}")
    if len(code) != 6 or not code.isdigit():
        raise ValueError(f"Invalid A-share code: {symbol}")
    return f"{code}.{market}"


def split_symbol(symbol: str) -> tuple[str, str]:
    normalized = normalize_symbol(symbol)
    code, market = normalized.split(".")
    return code, market


def to_vnpy_exchange(symbol: str) -> Exchange:
    _, market = split_symbol(symbol)
    if market == "SH":
        return Exchange.SSE
    return Exchange.SZSE


def to_akshare_symbol(symbol: str) -> str:
    code, _ = split_symbol(symbol)
    return code
