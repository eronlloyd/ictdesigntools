"""Plan a data hall from a compute requirement: requirements as building blocks in code.

* ``reference``: the BICSI 002 availability classes, the compute systems a rack holds and
  planning defaults, from ``data/planning.toml``.
* ``modules``: a ``Requirement`` and the ICT, electrical, mechanical and architectural
  modules that ``compose`` into a ``spaces.capacity.CapacityPlan``.
* ``fit``: a floor layout generated from a plan, checked, and compared with it (``drift``).
* ``sweep``: compose a requirement over ranges of settings, score the options, keep the
  Pareto front, rank them and search one setting for the smallest or largest that fits.

The roadmap for the planning tool is #197.
"""

from .fit import Fit, drift, fit_layout
from .modules import (
    DEFAULT_MODULES,
    Compute,
    Cooling,
    Draft,
    Hall,
    Module,
    Network,
    Power,
    Requirement,
    Support,
    compose,
)
from .reference import (
    CLASSES,
    AvailabilityClass,
    PlanningError,
    availability_class,
    availability_classes,
    default,
    system,
)
from .sweep import OBJECTIVES, Option, evaluate, pareto, rank, search, sweep, table

__all__ = ["Requirement", "Draft", "Module", "Compute", "Network", "Hall", "Power", "Cooling",
           "Support", "DEFAULT_MODULES", "compose", "CLASSES", "AvailabilityClass",
           "PlanningError", "availability_class", "availability_classes", "system",
           "default", "OBJECTIVES", "Option", "sweep", "evaluate", "pareto", "rank", "table",
           "search", "Fit", "fit_layout", "drift"]  # fmt: skip
