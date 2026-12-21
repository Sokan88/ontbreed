"""Read-only compatibility bindings for Resource Manager tables.

The round-28 Resource Manager stores normalized tables (``apple_qtl``,
``gdr_marker`` with ``marker_id``/``source_row``).  Older local query code and
the WP11 Provider expect the historical GDR column names.  A TEMP VIEW is a
connection-local object: creating one does not write the database file, and
``PRAGMA query_only`` is enabled after the views exist.  No fallback data is
invented; if neither the legacy table nor a recognized normalized table exists,
the query keeps failing explicitly.
"""
import sqlite3


_QTL_VIEW = '''CREATE TEMP VIEW IF NOT EXISTS gdr_qtl AS SELECT
  qtl_id AS rowid,
  label AS "QTL/GWAS Label",
  trait AS "Trait Name",
  trait_category AS "Trait Category",
  organism AS Organism,
  type AS Type,
  dataset AS Dataset,
  published_symbol AS "Published Symbol",
  p_value AS "P value",
  lod AS LOD,
  r2 AS R2,
  genome AS Genome,
  location AS Location,
  map AS Map,
  linkage_group AS "Linkage Group",
  population AS "Population/GWAS panel",
  maternal_parent AS "Maternal Parent",
  paternal_parent AS "Paternal Parent",
  citation AS Citation
FROM main.apple_qtl'''

_MARKER_VIEW = '''CREATE TEMP VIEW IF NOT EXISTS gdr_marker AS SELECT
  source_row AS rowid,
  unique_name AS "Unique Name",
  marker_name AS "Marker Name",
  organism AS Organism,
  mapped_organism AS "Mapped Organism",
  marker_type AS "Marker Type",
  map AS Map,
  linkage_group AS "Linkage Group",
  map_start AS "Map Position (Start)",
  map_stop AS "Map Position (Stop)",
  genome AS Genome,
  landmark AS Landmark,
  pos_start AS "Genome Position (Start)",
  pos_stop AS "Genome Position (Stop)",
  snp_array AS "SNP Array",
  array_id AS "Array ID",
  dbsnp_id AS "dbSNP ID",
  publication AS Publications
FROM main.gdr_marker'''


def _columns(con, table):
    return {r[1] for r in con.execute('PRAGMA table_info("%s")' % table)}


def install_compat_views(con):
    """Install connection-local legacy views when normalized tables are present.

    Returns a list of ``{"view": ..., "source": ...}`` records, empty when the
    database already has the historical schema (e.g. the production snapshot).
    """
    tables = {r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type IN ('table','view')")}
    installed = []
    try:
        if 'gdr_qtl' not in tables and 'apple_qtl' in tables:
            cols = _columns(con, 'apple_qtl')
            if {'qtl_id', 'label', 'trait', 'location'}.issubset(cols):
                con.execute(_QTL_VIEW)
                installed.append({'view': 'gdr_qtl', 'source': 'apple_qtl'})
        if 'gdr_marker' in tables:
            cols = _columns(con, 'gdr_marker')
            if 'marker_id' in cols and 'Unique Name' not in cols and 'source_row' in cols:
                con.execute(_MARKER_VIEW)
                installed.append({'view': 'gdr_marker', 'source': 'gdr_marker (normalized)'})
    except sqlite3.DatabaseError:
        # A legacy or partial schema may not expose all columns; leave the
        # original explicit query error in place rather than fabricating rows.
        return []
    return installed
