"""Copper cabling: balanced twisted pair and coaxial cable, following ANSI/TIA-568.2-D and
ISO/IEC 11801-1, laid out like ``optical`` so a design can switch media without learning a new
shape.

* ``media``: twisted-pair categories (5e to 8, Classes D to II) with their limits across
  frequency (insertion loss, NEXT, PSNEXT, ACRF, PSACRF, return loss, delay, skew and DC
  resistance), shielding codes, and coaxial cables with their attenuation by frequency
* ``transmission``: channel and permanent link limits for Categories 5e, 6 and 6A, and
  ``check()``, whether a planned link of spans meets them

Every quantity carries its unit in its name: ``_mhz``, ``_m``, ``_db``, ``_ns``, ``_ohm``.
"""
