"""Which files a thing takes.

The product sets the most anything takes (FILES_EXTENSIONS, FILES_MAX_SIZE,
FILES_MAX_FILES). The owner of the thing may ask for less, in the terms of
its offer::

    offers={"files": lambda item: {
        "extensions": ["pdf"], "max_size": "5M", "max_files": 3}}
"""

from dataclasses import dataclass

from flask import current_app
from splent_framework.params.schema import parse_size

OFFER = "files"
TERMS = {"extensions", "max_size", "max_files"}
#: What a form carries besides the file.
REQUEST_MARGIN = 1024 * 1024


@dataclass(frozen=True)
class Limits:
    #: None takes any file, an empty tuple none.
    extensions: tuple[str, ...] | None
    #: In bytes, None for no limit.
    max_size: int | None
    max_files: int

    def takes(self, name: str) -> bool:
        return self.extensions is None or name.lower().endswith(self.extensions)

    @property
    def accept(self) -> str:
        """The ``accept`` of a file input."""
        return ",".join(self.extensions or ())


def product_limits() -> Limits:
    config = current_app.config
    return Limits(
        _extensions(config.get("FILES_EXTENSIONS")),
        parse_size(config.get("FILES_MAX_SIZE")),
        int(config.get("FILES_MAX_FILES")),
    )


def limits_of(target) -> Limits:
    """What ``target`` takes. ValueError when its owner sets a term that is
    not one, so that a typo never leaves a limit out."""
    terms = target.terms(OFFER)
    unknown = sorted(set(terms) - TERMS)
    if unknown:
        raise ValueError(f"A {target.key} sets {unknown[0]!r}, not a term of files")
    most = product_limits()
    asked = terms.get("max_files")
    return Limits(
        _both(most.extensions, _extensions(terms.get("extensions"))),
        _least(most.max_size, parse_size(terms.get("max_size") or 0)),
        most.max_files if asked is None else min(int(asked), most.max_files),
    )


def _extensions(value) -> tuple[str, ...] | None:
    if value is None:
        return None
    items = value.split(",") if isinstance(value, str) else value
    names = [str(item).strip().lower().lstrip(".") for item in items]
    if "*" in names:
        return None
    return tuple(dict.fromkeys(f".{name}" for name in names if name))


def _both(most, asked):
    if most is None or asked is None:
        return asked if most is None else most
    return tuple(name for name in asked if name.endswith(most))


def _least(*sizes):
    return min((size for size in sizes if size is not None), default=None)
