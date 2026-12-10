"""Cabling: what joins one equipment port to another.

* ``cables``: cable types, cable lines, weights and tension limits
* ``assemblies``: patch cords, trunks and breakouts with NetBox cable profiles
* ``connectors``: connector footprints, port layouts and patch panel faces
* ``connections``: cables between ports, with lane-by-lane traces and duplex polarity
* ``channels``: whole channels through assemblies and the parts that join them: checks, loss
  budgets and drawings
* ``polarity``: array polarity methods A, B, C, U1 and U2
* ``crossconnect``: cross-connect drawings between racks
* ``trace``: TRACE records of rack connections, their checks, schedule and path traces
* ``splices``: fiber color code, splice plans, schedules and splice diagrams
"""
