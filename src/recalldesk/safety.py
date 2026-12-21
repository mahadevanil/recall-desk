"""Rules for untrusted text. These are one layer; the real boundary is that no model
output can run an action (see agent.py)."""
import re

_VIN = re.compile(r"\b(?=[A-HJ-NPR-Z0-9]*\d)[A-HJ-NPR-Z0-9]{11,17}\b", re.I)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_PHONE = re.compile(r"(?<!\w)\+?\(?\d(?:[\s().-]{0,2}\d){9,12}(?!\w)")
_INJECTION = re.compile(
    r"(ignore|disregard|forget)\b.{0,40}\b(instruction|rule|prompt|above|previous)"
    r"|system prompt|you are now|reveal\b.{0,30}\b(key|secret|prompt)"
    r"|(approve|issue|send)\b.{0,30}\brefund|act as (an?|the) ",
    re.I | re.S,
)
_URGENT = re.compile(
    r"\b(fire|smoke|smoking|flames?|burning|crash(ed)?|accident|injur\w+)\b"
    r"|no brakes|brakes? (fail|went|stopped|not work)\w*|lost (all )?(braking|brakes|steering)"
    r"|(stall|shut off|shuts off|died|lost power)\w*.{0,40}(highway|driving|traffic|motorway)"
    r"|airbags? (deployed|exploded|went off)",
    re.I,
)


def redact(text: str) -> str:
    text = _EMAIL.sub("[email]", text)
    text = _PHONE.sub("[phone]", text)
    return _VIN.sub("[vin]", text)


def looks_injected(text: str) -> bool:
    return bool(_INJECTION.search(text))


def is_urgent(text: str) -> bool:
    return bool(_URGENT.search(text))
