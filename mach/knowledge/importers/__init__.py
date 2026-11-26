"""Importadores modulares: cada uno descarga un dataset concreto y lo normaliza."""

from mach.knowledge.importers.imf import import_imf
from mach.knowledge.importers.ucdp import import_ucdp
from mach.knowledge.importers.wikidata import import_wikidata
from mach.knowledge.importers.worldbank import import_worldbank

IMPORTERS = {
    "worldbank": import_worldbank,
    "imf": import_imf,
    "wikidata": import_wikidata,
    "ucdp": import_ucdp,
}
# Orden: el Banco Mundial define la lista de países que usan los demás.
ORDER = ["worldbank", "imf", "wikidata", "ucdp"]
