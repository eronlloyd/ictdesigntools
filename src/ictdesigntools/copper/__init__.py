"""Copper cabling: balanced twisted pair and coaxial cable, following ANSI/TIA-568.2-D and
ISO/IEC 11801-1, laid out like ``optical`` so a design can switch media without learning a new
shape.

* ``media``: twisted-pair categories (5e to 8, Classes D to II) with their limits across
  frequency (insertion loss, NEXT, PSNEXT, ACRF, PSACRF, return loss, delay, skew and DC
  resistance), shielding codes, and coaxial cables with their attenuation by frequency
* ``transmission``: channel and permanent link limits for Categories 5e, 6 and 6A, and
  ``check()``, whether a planned link of spans meets them
* ``components``: connecting hardware by category, and coaxial splitters
* ``interfaces``: BASE-T, DOCSIS and SDI, and whether a link meets them
* ``budget``: RF level budgets for coaxial distribution, downstream and upstream
* ``testing``: certification from field tester readings: accuracy levels, marginal results,
  the 3 dB return loss rule and wire map faults
* ``pinouts``: T568A and T568B wiring, signals and PoE pins on an RJ45, and their drawing
* ``poe``: Power over Ethernet: each port's power after cable loss, and a switch's PoE
  budget, supply and heat

Every quantity carries its unit in its name: ``_mhz``, ``_m``, ``_db``, ``_ns``, ``_ohm``,
``_w``, ``_v``, ``_a``.
"""
