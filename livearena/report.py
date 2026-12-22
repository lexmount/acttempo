"""Bind LiveArena routes to the shared Webstone report structure."""

from harness.reporting.templates import PAGE_ROLES, Page, TrackTemplate, Variant

PAGES = (
    ("home", "home", "Overview", "core-comparison"),
    ("coverage", "datasets", "Benchmark coverage", "inventory"),
    ("grid", "results", "Skydive recording", "comparison"),
    ("gui", "results", "Interface tasks", "inventory"),
    ("actions", "results", "Voice controls", "inventory"),
    ("speech", "results", "Transcription", "inventory"),
    ("turns", "results", "Turn-taking", "inventory"),
    ("stream", "results", "Freefall Live", "inventory"),
    ("live", "results", "Live audio & video", "comparison"),
    ("latency", "results", "Timing", "comparison"),
    ("methods", "methodology", "Methods & sources", "protocol"),
)

TEMPLATE = TrackTemplate(
    "computer-use",
    1,
    (
        Variant(
            "diagnostic",
            1,
            tuple(Page(key, role, "#" + key, title) for key, role, title, _ in PAGES),
            absent=frozenset({"changes", "interpretation", "review", "reproduce"}),
        ),
    ),
)


def layout():
    variant = TEMPLATE.variant("diagnostic")
    for page, (_, _, _, slot) in zip(variant.pages, PAGES, strict=True):
        if slot not in PAGE_ROLES[page.role]:
            raise ValueError(f"Unknown slot for {page.key}")
    return {
        "template": TEMPLATE.record(variant.name),
        "pages": [
            {
                "key": page.key,
                "role": page.role,
                "route": page.route,
                "title": page.title,
                "slot": slot,
            }
            for page, (_, _, _, slot) in zip(variant.pages, PAGES, strict=True)
        ],
    }
