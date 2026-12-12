# app/settings/categories.py
from __future__ import annotations

from enum import StrEnum


class Category(StrEnum):
    FILE = "File"
    EDIT = "Edit"
    VIEW = "View"
    DRAW = "Draw"
    LOADS = "Loads"
    ANALYSIS = "Analysis"
    MANAGEMENT = "Management"
    SETTINGS = "Settings"
    TOOLS = "Tools"
    MODEL = "Model"
    DEBUG = "Debug"
    CONVERT = "Convert"


CATEGORY_ORDER: tuple[Category, ...] = tuple(Category)

CATEGORY_LABELS: dict[Category, str] = {
    Category.FILE: "File",
    Category.EDIT: "Edit",
    Category.VIEW: "View",
    Category.DRAW: "Draw",
    Category.LOADS: "Loads",
    Category.ANALYSIS: "Analysis",
    Category.MANAGEMENT: "Management",
    Category.SETTINGS: "Settings",
    Category.TOOLS: "Tools",
    Category.MODEL: "Model",
    Category.DEBUG: "Debug",
    Category.CONVERT: "Convert",
}

FALLBACK_CATEGORY: Category = Category.TOOLS


def resolve_category(category: Category | str | None) -> Category:
    if isinstance(category, Category):
        return category
    if isinstance(category, str):
        key = category.strip()
        if key in Category._value2member_map_:
            return Category(key)
        upper = key.upper()
        if upper in Category.__members__:
            return Category[upper]
    return FALLBACK_CATEGORY


def category_label(category: Category | str | None) -> str:
    resolved = resolve_category(category)
    return CATEGORY_LABELS.get(resolved, resolved.value)


def category_order(category: Category | str | None) -> int:
    resolved = resolve_category(category)
    return CATEGORY_ORDER.index(resolved)