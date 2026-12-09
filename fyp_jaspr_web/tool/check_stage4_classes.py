"""Report Stage 4 classes that no stylesheet declares.

The Adaptive Design cards shipped with `cqr-design*` selectors that existed in
the Dart component and in no stylesheet at all, so every card fell back to
user-agent defaults. This check makes that failure mode visible instead of
relying on someone noticing it in a screenshot.
"""

import pathlib
import re

COMPONENTS = [
    "lib/features/assessment/presentation/components/adaptive_design_cards.dart",
    "lib/features/assessment/presentation/components/stage4_adaptive_routing_panel.dart",
    "lib/features/assessment/presentation/components/stage_four_question_development.dart",
    "lib/features/assessment/presentation/components/adaptive_preparation_panel_v2.dart",
]

root = pathlib.Path(".")
css = " ".join(
    p.read_text(encoding="utf-8", errors="ignore")
    for p in (root / "web").glob("*.css")
)

names = set()
for name in COMPONENTS:
    src = (root / name).read_text(encoding="utf-8")
    for match in re.finditer(r"classes:\s*'([^']*)'", src):
        for token in match.group(1).split():
            if "$" in token or not token.strip():
                continue
            names.add(token)

missing = sorted(
    n for n in names if not re.search(r"\." + re.escape(n) + r"(?![\w-])", css)
)

print(f"classes emitted by the four Stage 4 components: {len(names)}")
if missing:
    print(f"with no matching selector ({len(missing)}):")
    for n in missing:
        print("   ", n)
else:
    print("every emitted class has a matching selector")
