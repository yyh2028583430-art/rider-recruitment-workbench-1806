STATES = (
    "new",
    "collecting",
    "complete",
    "booked",
    "interviewed",
    "hired",
    "rejected",
    "handoff",
)

LEGAL_TRANSITIONS = {
    "new": {"collecting", "rejected", "handoff"},
    "collecting": {"complete", "rejected", "handoff"},
    "complete": {"booked", "rejected", "handoff"},
    "booked": {"interviewed", "complete", "rejected", "handoff"},
    "interviewed": {"hired", "rejected", "handoff"},
    "hired": set(),
    "rejected": set(),
    "handoff": set(),
}


def can_transition(src: str, dst: str) -> bool:
    return dst in LEGAL_TRANSITIONS.get(src, set())


def legal_pairs() -> list[tuple[str, str]]:
    return [(s, d) for s in STATES for d in STATES if can_transition(s, d)]


def all_pairs() -> list[tuple[str, str]]:
    return [(s, d) for s in STATES for d in STATES]
