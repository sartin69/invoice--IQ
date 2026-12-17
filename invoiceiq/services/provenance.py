"""Best-effort per-field page provenance.

Only pages whose extracted text visibly contains the field's value are reported.
A field with no match gets no entry: provenance is never guessed or invented.
"""
import re
from datetime import date
from decimal import Decimal

from invoiceiq.models import Invoice

PAGE_MARKER = re.compile(r"^\[Page (\d+)\]\s*$", re.M)
SKIP = {"field_status", "source_pages", "line_items"}
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


def split_pages(text: str) -> dict[int, str]:
    """Map page number -> page text using the `[Page n]` markers added at ingestion."""
    marks = list(PAGE_MARKER.finditer(text))
    pages: dict[int, str] = {}
    for i, mark in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        pages[int(mark.group(1))] = text[mark.end():end]
    return pages


def _norm(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def _decimal_variants(value: Decimal) -> set[str]:
    variants = {f"{value:f}", f"{value:,.2f}", f"{value:.2f}", f"{value:,f}"}
    if value == value.to_integral_value():
        variants |= {f"{int(value)}", f"{int(value):,}"}
    return variants


def _ordinal(day: int) -> str:
    return f"{day}th" if 10 <= day % 100 <= 20 else f"{day}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(day % 10, 'th') }"


def _date_variants(value: date) -> set[str]:
    """Written forms of a date that count as 'the document says this date'.

    Numeric day/month forms are included only when the order is unambiguous (day > 12, or day == month),
    mirroring the parser: `03/04/2026` is not accepted as evidence for a particular date.
    """
    variants = {value.isoformat(), f"{value.year}/{value.month:02d}/{value.day:02d}", f"{value.year}.{value.month:02d}.{value.day:02d}"}
    full = MONTHS[value.month - 1]
    names = {full, full[:3]} | ({"Sept"} if value.month == 9 else set())
    for name in names:
        for suffix in ("", "."):
            label = name + (suffix if len(name) < len(full) else "")
            for day in {str(value.day), f"{value.day:02d}", _ordinal(value.day)}:
                for sep in (" ", "-"):
                    variants |= {f"{day}{sep}{label}{sep}{value.year}", f"{day}{sep}{label},{sep}{value.year}",
                                 f"{label}{sep}{day}{sep}{value.year}", f"{label}{sep}{day},{sep}{value.year}"}
    if value.day > 12 or value.day == value.month:
        for sep in ("/", "-", "."):
            variants |= {f"{value.day}{sep}{value.month}{sep}{value.year}", f"{value.day:02d}{sep}{value.month:02d}{sep}{value.year}"}
    return variants


def _found(variants: set[str], page_text: str, numeric: bool) -> bool:
    haystack = _norm(page_text)
    for variant in variants:
        needle = _norm(variant)
        pattern = rf"(?<![\d.,]){re.escape(needle)}(?![\d])" if numeric else re.escape(needle)
        if re.search(pattern, haystack):
            return True
    return False


def locate_sources(invoice: Invoice, text: str) -> dict[str, list[int]]:
    pages = split_pages(text)
    if not pages:
        return {}
    result: dict[str, list[int]] = {}
    for name in type(invoice).model_fields:
        if name in SKIP:
            continue
        value = getattr(invoice, name)
        if value is None:
            continue
        if isinstance(value, Decimal):
            variants, numeric = _decimal_variants(value), True
        elif isinstance(value, date):
            variants, numeric = _date_variants(value), False
        else:
            variants, numeric = {str(value)}, False
        hits = [number for number, page_text in sorted(pages.items()) if _found(variants, page_text, numeric)]
        if hits:
            result[name] = hits
    return result
