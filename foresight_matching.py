"""Literal phrase matching with Unicode word boundaries."""
import re
from functools import lru_cache


@lru_cache(maxsize=1024)
def _pattern(phrase: str, stem: bool) -> re.Pattern:
    literal = r'\s+'.join(re.escape(word) for word in phrase.split())
    suffix = r'[^\W\d_]*' if stem else ''
    return re.compile(rf'(?<!\w){literal}{suffix}(?!\w)', re.IGNORECASE)


def contains_phrase(text: str, phrase: str, *, stem: bool = False) -> bool:
    """Match the whole phrase, optionally allowing an alphabetic suffix."""
    phrase = ' '.join(phrase.split())
    return bool(phrase and _pattern(phrase, stem).search(text))


# These particular default scenario terms were intentionally stored as stems.
_SCENARIO_STEMS = frozenset({'polariz', 'adapt', 'cooperat', 'decentraliz'})


def contains_scenario_keyword(text: str, keyword: str) -> bool:
    return contains_phrase(text, keyword, stem=keyword.strip().lower() in _SCENARIO_STEMS)
