"""Historical permissive implementation; diagnostic only, never release evidence."""

from .parse_rule import parse_rule
from .detector import detect_conflict

__all__ = ["parse_rule", "detect_conflict"]
