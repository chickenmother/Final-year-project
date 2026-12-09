"""WS4.2: compare test reports across placement patterns (modular package)."""
from __future__ import annotations

from common.compare.metrics import (  # noqa: F401
    AGG_METRICS,
    CHAIN_STAGES,
    FIELDS,
    PLACEMENT_ORDER,
    _config_key,
    _median,
    add_deltas,
    aggregate,
    chain_label,
    load,
    pick,
    summarise,
)
from common.compare.render import (  # noqa: F401
    _cpu_cell,
    _delta_text,
    _fmt,
    _tier,
    _verdict,
    aggregate_markdown,
    compare,
    csv_text,
    markdown,
    write_outputs,
)
from common.compare.validity import (  # noqa: F401
    MIN_Z_FPS,
    _leg_rtt,
    _legs,
    annotate,
    load_applied,
    validity,
)
