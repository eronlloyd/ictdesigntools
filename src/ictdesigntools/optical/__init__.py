"""Optical fibre links, in metric units following ITU-T.

* ``fiber``: fibre performance classes (IEC), ITU-T fibre Recommendations, WDM bands, cables
* ``components``: connector attenuation and return loss grades (IEC 61753-1), splitter
  limits (ITU-T G.671), combined return loss
* ``budget``: optical loss and power budgets (ITU-T G.957, G.959.1, G.984.2, G.Sup39)

Every quantity carries its unit in its name: ``_nm``, ``_km``, ``_db``, ``_dbm``, ``_db_per_km``.
"""
