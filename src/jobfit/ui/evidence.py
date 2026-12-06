"""Finds each field's evidence quotes in the posting's text and marks them, so
the job page can show which words each extracted value came from.

Each field's evidence is a list of quotes, one per place in the text, each
looked for on its own, ignoring case, spacing and list bullets. A quote with
"…" or "..." skipped words, so its parts are looked for separately. A quote
that isn't in the text (the model or annotator changed its words) is returned
as missing, to be shown under its field instead.
"""

from __future__ import annotations

import html
import itertools
import re
from dataclasses import dataclass, field

# Under 3 characters, a piece matches by chance more often than not.
MIN_QUOTE_LENGTH = 3
# Marks words a quote left out.
_ELLIPSIS = re.compile(r"\s*(?:\.\.\.|…)\s*")
# Between two words of a quote: any spacing, and list bullets, since a quote
# can run from one bullet point into the next.
_GAP = r"[\s•·▪◦*–-]+"


@dataclass
class Found:
    """Where each field's quotes are, and the ones that couldn't be found."""

    spans: list[tuple[int, int, str]] = field(default_factory=list)  # start, end, field
    missing: dict[str, list[str]] = field(default_factory=dict)


def find_quotes(text: str, evidence: dict[str, list[str]]) -> Found:
    found = Found()
    for name, quotes in evidence.items():
        for piece in (part for quote in quotes for part in _ELLIPSIS.split(quote.strip())):
            piece = piece.strip(" \"'“”‘’")
            if len(piece) < MIN_QUOTE_LENGTH:
                continue
            words = (re.escape(word) for word in piece.split())
            match = re.search(_GAP.join(words), text, re.IGNORECASE)
            if match:
                found.spans.append((match.start(), match.end(), name))
            else:
                found.missing.setdefault(name, []).append(piece)
    return found


def highlighted_html(
    text: str, spans: list[tuple[int, int, str]], colors: dict[str, str], labels: dict[str, str]
) -> str:
    """The text, escaped, with each span in a <mark> of its field's colour.
    Where quotes overlap, the mark has the first field's colour and its tooltip
    names every field."""
    cuts = sorted({0, len(text), *(i for start, end, _ in spans for i in (start, end))})
    parts = []
    for start, end in itertools.pairwise(cuts):
        segment = html.escape(text[start:end])
        names = list(dict.fromkeys(n for s, e, n in spans if s <= start and end <= e))
        if names:
            tooltip = html.escape(", ".join(labels[name] for name in names), quote=True)
            parts.append(
                f'<mark title="{tooltip}" style="background: {colors[names[0]]}; '
                f'color: inherit; border-radius: 3px; padding: 0 1px">{segment}</mark>'
            )
        else:
            parts.append(segment)
    return "".join(parts)
