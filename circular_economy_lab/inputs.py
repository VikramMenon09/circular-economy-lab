"""Bounded, strict input parsing before the pure comparison model is called."""

import json
import re
import unicodedata
from fractions import Fraction

from .model import Factors, Scenario

MAX_INPUT_BYTES = 65_536
MAX_SERVICE_USES = 1_000_000_000
MAX_LIFESPANS = 32
MAX_FACTOR = Fraction(1_000_000_000_000)
DECIMAL = re.compile(r"(?:0|[1-9][0-9]{0,12})(?:\.[0-9]{1,12})?\Z")


class InputError(ValueError):
    """An input cannot be interpreted within the declared model contract."""


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError(f"Duplicate field: {key!r}")
        result[key] = value
    return result


def _integer_token(token: str) -> int:
    if len(token) > 12:
        raise InputError("JSON integer token exceeds the size limit")
    return int(token)


def _reject_float(token: str):
    raise InputError(
        "Decimal factors must be quoted decimal strings; JSON floats are not accepted"
    )


def _reject_constant(token: str):
    raise InputError("Nonfinite JSON values are not accepted")


def _object(value: object, fields: set[str], name: str) -> dict:
    if not isinstance(value, dict):
        raise InputError(f"{name} must be an object")
    if set(value) != fields:
        missing = sorted(fields - set(value))
        extra = sorted(set(value) - fields)
        raise InputError(
            f"{name} has missing fields {missing} or unknown fields {extra}"
        )
    return value


def _text(value: object, name: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise InputError(f"{name} must be nonblank text of at most {limit} characters")
    if any(
        unicodedata.category(character) == "Cc" and character not in "\n\t"
        for character in value
    ):
        raise InputError(f"{name} contains unsupported control characters")
    # Lone surrogate escapes are valid JSON syntax but not valid UTF-8 report text.
    if any(0xD800 <= ord(character) <= 0xDFFF for character in value):
        raise InputError(f"{name} contains an unpaired Unicode surrogate")
    return value


def _positive_integer(value: object, name: str) -> int:
    if type(value) is not int or not 1 <= value <= MAX_SERVICE_USES:
        raise InputError(f"{name} must be an integer from 1 to {MAX_SERVICE_USES}")
    return value


def _factor(value: object, name: str) -> Fraction:
    if not isinstance(value, str) or len(value) > 26 or not DECIMAL.fullmatch(value):
        raise InputError(
            f"{name} must be a nonnegative plain decimal string with at most 12 decimal places"
        )
    parsed = Fraction(value)
    if parsed > MAX_FACTOR:
        raise InputError(f"{name} exceeds 1000000000000")
    return parsed


def parse_input(raw: bytes) -> Scenario:
    if not isinstance(raw, bytes) or len(raw) > MAX_INPUT_BYTES:
        raise InputError(f"Input must be at most {MAX_INPUT_BYTES} bytes")
    try:
        decoded = raw.decode("utf-8")
        data = json.loads(
            decoded,
            object_pairs_hook=_unique_object,
            parse_int=_integer_token,
            parse_float=_reject_float,
            parse_constant=_reject_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise InputError("Input must be a bounded UTF-8 JSON object") from error
    data = _object(
        data,
        {
            "schema_version",
            "name",
            "currency",
            "service_uses",
            "lifespans",
            "reusable",
            "single_use",
            "system_boundary",
            "provenance",
        },
        "input",
    )
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise InputError("schema_version must be integer 1")
    name = _text(data["name"], "name", 120)
    currency = _text(data["currency"], "currency", 12)
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{2,11}", currency):
        raise InputError(
            "currency must be one 3–12 character uppercase unit identifier, such as USD"
        )
    n = _positive_integer(data["service_uses"], "service_uses")
    lifespans = data["lifespans"]
    if not isinstance(lifespans, list) or not 1 <= len(lifespans) <= MAX_LIFESPANS:
        raise InputError(f"lifespans must contain 1–{MAX_LIFESPANS} values")
    lifespans = tuple(_positive_integer(value, "lifespan") for value in lifespans)
    if len(set(lifespans)) != len(lifespans):
        raise InputError("lifespans must not contain duplicates")
    reusable = _object(
        data["reusable"],
        {
            "acquisition_cost",
            "embodied_kg_co2e",
            "wash_cost_per_use",
            "wash_kg_co2e_per_use",
        },
        "reusable",
    )
    single = _object(
        data["single_use"], {"acquisition_cost", "embodied_kg_co2e"}, "single_use"
    )
    boundary = _text(data["system_boundary"], "system_boundary", 2000)
    provenance = _object(
        data["provenance"], {"kind", "description", "sources"}, "provenance"
    )
    if provenance["kind"] not in ("hypothetical", "user_supplied"):
        raise InputError("provenance.kind must be hypothetical or user_supplied")
    description = _text(provenance["description"], "provenance.description", 2000)
    sources = provenance["sources"]
    if not isinstance(sources, list) or len(sources) > 8:
        raise InputError("provenance.sources must be a list of at most 8 citations")
    sources = tuple(_text(value, "provenance source", 500) for value in sources)
    return Scenario(
        name=name,
        currency=currency,
        service_uses=n,
        lifespans=lifespans,
        reusable=Factors(
            *(
                _factor(reusable[key], f"reusable.{key}")
                for key in ("acquisition_cost", "embodied_kg_co2e")
            )
        ),
        single_use=Factors(
            *(
                _factor(single[key], f"single_use.{key}")
                for key in ("acquisition_cost", "embodied_kg_co2e")
            )
        ),
        wash_cost_per_use=_factor(
            reusable["wash_cost_per_use"], "reusable.wash_cost_per_use"
        ),
        wash_kg_co2e_per_use=_factor(
            reusable["wash_kg_co2e_per_use"], "reusable.wash_kg_co2e_per_use"
        ),
        system_boundary=boundary,
        provenance_kind=provenance["kind"],
        provenance_description=description,
        provenance_sources=sources,
    )
