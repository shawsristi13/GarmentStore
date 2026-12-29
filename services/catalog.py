"""Industry-neutral product variant attribute helpers."""

from __future__ import annotations

from collections.abc import Mapping
import json


def parse_variant_attributes(value: str | Mapping | None) -> dict[str, str]:
    """Parse a mapping or newline-separated ``Key: Value`` text block."""
    if value is None or value == "":
        return {}

    if isinstance(value, Mapping):
        pairs = list(value.items())
    elif isinstance(value, str):
        pairs = []
        for line_number, raw_line in enumerate(value.splitlines(), start=1):
            line = raw_line.strip()
            if not line:
                continue
            key, separator, raw_value = line.partition(":")
            if not separator:
                raise ValueError(
                    f"Attribute line {line_number} must use 'Key: Value' format."
                )
            pairs.append((key, raw_value))
    else:
        raise ValueError("Variant attributes must be text or a key-value mapping.")

    if len(pairs) > 20:
        raise ValueError("A variant can have at most 20 custom attributes.")

    normalized: dict[str, str] = {}
    for raw_key, raw_value in pairs:
        if not isinstance(raw_key, str) or not isinstance(raw_value, str):
            raise ValueError("Attribute names and values must be text.")
        key = raw_key.strip().lower()
        item_value = raw_value.strip()
        if not key or not item_value:
            raise ValueError("Attribute names and values cannot be empty.")
        if len(key) > 40:
            raise ValueError("Attribute names cannot exceed 40 characters.")
        if len(item_value) > 120:
            raise ValueError("Attribute values cannot exceed 120 characters.")
        if key in normalized:
            raise ValueError(f"Duplicate variant attribute: {key}.")
        normalized[key] = item_value

    normalized = dict(sorted(normalized.items()))
    serialized = json.dumps(
        normalized,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    # attributes participates in a PostgreSQL B-tree uniqueness constraint.
    # Bound its encoded size to stay safely below PostgreSQL index-row limits.
    if len(serialized) > 1800:
        raise ValueError(
            "Combined variant attributes are too large. "
            "Reduce the number or length of attributes."
        )
    return normalized


def format_variant_attributes(
    attributes: Mapping | None,
    size: str | None = None,
    color: str | None = None,
    unit_of_measure: str | None = None,
) -> str:
    """Format legacy size/colour plus custom attributes for UI labels."""
    values = dict(attributes or {})
    if size and "size" not in values:
        values["size"] = size
    if color and "color" not in values:
        values["color"] = color

    parts = [
        f"{str(key).replace('_', ' ').title()}: {value}"
        for key, value in sorted(values.items())
        if value is not None and str(value).strip()
    ]
    detail = " · ".join(parts) if parts else "Standard"
    if unit_of_measure:
        detail = f"{detail} ({unit_of_measure})"
    return detail


def format_custom_attributes_for_input(
    attributes: Mapping | None,
    size: str | None = None,
    color: str | None = None,
) -> str:
    """Format custom attributes, excluding values already shown in legacy fields."""
    values = dict(attributes or {})
    if size and str(values.get("size", "")).casefold() == size.casefold():
        values.pop("size", None)
    if color and str(values.get("color", "")).casefold() == color.casefold():
        values.pop("color", None)
    return "\n".join(
        f"{key}: {value}"
        for key, value in sorted(values.items())
    )
