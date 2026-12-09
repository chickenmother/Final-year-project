"""WS3.5 stage-chain routing model and pixel channel helpers."""
from __future__ import annotations

from common.placement import STAGES, next_stage, resolve_chain

STATE = "state"
PIXELS = "pixels"
CHANNELS = (STATE, PIXELS)
PIXEL_FORMATS = ("jpeg", "raw")  # raw is opt-in (2.8 MB/frame at 720p)


class PipelineError(ValueError):
    """A chain that cannot be executed as asked."""


def _stage(stage):
    stage = str(stage).strip().upper()
    if stage not in STAGES:
        raise PipelineError(f"unknown stage {stage!r}")
    return stage


class Chain:
    """A validated stage -> tier table with routing helpers."""

    def __init__(self, tasks):
        chain = resolve_chain(tasks)
        self.tasks = dict(chain["stages"])
        self.stream_tier = chain["stream_tier"]
        self.pixel_channel = chain["pixel_channel"]
        self.crossings = list(chain["crossings"])

    @property
    def pattern(self):
        """``{"A": "X", ...}`` as the wire/report form."""
        return dict(self.tasks)

    def owner(self, stage):
        return self.tasks[_stage(stage)]

    def stages_of(self, tier):
        tier = str(tier).strip().upper()
        return [stage for stage in STAGES if self.tasks[stage] == tier]

    def route(self, stage):
        """Where ``stage`` runs, what follows it and how that is shipped."""
        stage = _stage(stage)
        nxt = next_stage(stage)
        next_tier = self.tasks[nxt] if nxt else None
        crossing = bool(nxt) and next_tier != self.tasks[stage]
        return {
            "stage": stage,
            "tier": self.tasks[stage],
            "next": nxt,
            "next_tier": next_tier,
            "next_owner": next_tier,
            "crossing": crossing,
            "kind": ((PIXELS if nxt == "E" else STATE) if crossing else None),
        }

    def first(self):
        """Routing entry for A: the tick always starts at the chain head."""
        return self.route("A")

    def local_run(self, stage, tier):
        """Longest run of stages from ``stage`` that ``tier`` executes alone."""
        tier = str(tier).strip().upper()
        stages = []
        while stage is not None and self.tasks[stage] == tier:
            stages.append(stage)
            stage = next_stage(stage)
        return stages, stage

    def describe(self):
        from common.placement import describe_chain

        return describe_chain(self.tasks)

    def __eq__(self, other):
        return isinstance(other, Chain) and other.tasks == self.tasks

    def __repr__(self):
        return f"Chain({self.tasks})"


def plan_tick(chain, tier, keys=""):
    """What the tier that owns A does for one tick (dry-run helper)."""
    if not isinstance(chain, Chain):
        chain = Chain(chain)
    tier = str(tier).strip().upper()
    entry = chain.first()
    if entry["tier"] != tier:
        return {"run": [], "forward": "A", "kind": STATE}
    run, forward = chain.local_run("A", tier)
    kind = None
    if forward is not None:
        kind = PIXELS if forward == "E" else STATE
    return {"run": run, "forward": forward, "kind": kind}


def pixel_format(raw=False, quality=None):
    """Report label for the D->E channel: ``jpeg85`` / ``raw``."""
    if raw:
        return "raw"
    if quality:
        return f"jpeg{int(quality)}"
    return "jpeg"
