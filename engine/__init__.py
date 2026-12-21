"""WP11 engine: provider, identity, relations, rules.

One engine for every user. Developer snapshot and a user-built database are
opened through the same provider; nothing is fabricated when data is absent.
"""
from .provider import Provider, CoverageError, default_paths
from .identity import Identity, material_id, KINDS, LINK_KINDS
from .relations import Relations, parse_location, GDDH13
from .rules import Rules, SUPPORTED, REFUTED, UNKNOWN, CONFLICTED

__all__ = ['Provider', 'CoverageError', 'default_paths', 'Identity', 'material_id',
           'KINDS', 'LINK_KINDS', 'Relations', 'parse_location', 'GDDH13', 'Rules',
           'SUPPORTED', 'REFUTED', 'UNKNOWN', 'CONFLICTED']
