"""Render the proposed Adaptive Design card layout for review.

Emits two standalone pages that share one card markup template:

  before.html  links the CURRENT stylesheet (a copy of the file as it is now)
  after.html   links the same stylesheet plus the PROPOSED card block

The markup is the structure `adaptive_design_cards.dart` actually emits, so
what the screenshots show is the real component's DOM, not a redrawing of it.
"""

from pathlib import Path

OUT = Path(__file__).parent

LONG_STEM = (
    "Based on the description above, how interested would you be in this "
    "fast-food outlet with dine-in and takeaway?"
)
LONG_WORDING = (
    "Would you still consider this outlet if it were only open during weekday "
    "lunch hours, and how would that change the number of times you visit each "
    "month?"
)
NO_MAPPING = (
    "Not established — no verified mapping from this question to a fixed "
    "research objective is recorded"
)
RULE = (
    "Show Q01 when the respondent has recorded a confirmed business context. "
    "No answer-based skip."
)
CONTRIB = (
    "Interest in the described offer is the first gate on every later question: "
    "a respondent who is not interested in the outlet is not asked what they "
    "would pay for it."
)
LIMIT = (
    "A stated interest rating is not a purchase commitment, and it carries no "
    "information about the price the respondent would accept. It cannot "
    "substitute for the exact-offer measurement."
)
INDEP_LIMIT = (
    "Sampling eligibility remains separate; independence does not establish "
    "student membership or fielding authority."
)


def row(label, value):
    return (
        '<div class="cqr-design__row">'
        f'<span class="cqr-design__k">{label}</span>'
        f'<span class="cqr-design__v">{value}</span>'
        "</div>"
    )


def card(title, state, state_class, rows, flag=None, button=None):
    parts = [
        '<article class="cqr-design">',
        '<div class="cqr-design__head">',
        f'<h4 class="cqr-design__title">{title}</h4>',
        f'<span class="cqr-design__state {state_class}">{state}</span>',
        "</div>",
    ]
    parts += [row(k, v) for k, v in rows]
    if button:
        parts.append(f"<button type=\"button\">{button}</button>")
    if flag:
        parts.append(f'<p class="cqr-design__flag">{flag}</p>')
    parts.append("</article>")
    return "".join(parts)


INDEPENDENT = card(
    "Independent question",
    "Independence confirmed",
    "is-on",
    [
        ("Related research objectives", "O02 — Stated preference among the allowed service modes"),
        ("Related questionnaire questions", "Q12"),
        ("Question wording", LONG_WORDING),
        ("Routing decision", "Independent — no conditional clauses required."),
        ("Adaptive rule", "Ask independently; no answer-based condition or skip."),
        ("Research contribution", "Stated preference for trading hours is a sampling property, not a routing condition; asking it of every respondent keeps the comparison unbiased."),
        ("Research limitation", INDEP_LIMIT),
    ],
)

FIXED_CORE = card(
    LONG_STEM,
    "In force",
    "is-on",
    [
        ("Related research objectives", NO_MAPPING),
        ("Related questionnaire questions", "Q01"),
        ("Question wording", LONG_STEM),
        ("Adaptive rule", RULE),
        ("Research contribution", CONTRIB),
        ("Research limitation", LIMIT),
    ],
)

PROPOSED = card(
    "Exclude the price-sensitivity question when the respondent rejects the priced offer",
    "Proposed",
    "is-off",
    [
        ("Related research objectives", "O03 — Stated acceptability of the exact priced offer"),
        ("Related questionnaire questions", "Q07"),
        ("Question wording", "If the set were priced at RM 18.90, would you order it?"),
        ("Adaptive rule", "Show Q07 only when Q06 records acceptance of the priced offer. Withhold Q07 when the offer is rejected."),
        ("Research contribution", "Keeps the acceptability measure conditional on the offer actually being considered."),
        ("Research limitation", "Withholding Q07 leaves the price-acceptability objective uncovered for respondents who reject the offer."),
    ],
    flag="Proposed — awaiting owner adoption. A proposal is not a rule and is not applied to respondents.",
)

REJECTED = card(
    "Withhold the loyalty-programme question when the respondent has never visited",
    "Rejected",
    "is-rejected",
    [
        ("Related research objectives", "O05 — Visit frequency and repeat behaviour"),
        ("Related questionnaire questions", "Q10"),
        ("Question wording", "How many times have you used this outlet's loyalty programme?"),
        ("Adaptive rule", "Withhold Q10 when Q04 records no prior visit."),
        ("Research contribution", "Removes a question a first-time respondent cannot answer."),
        ("Research limitation", "The gate was refused: it removes the only frequency measure for first-time respondents."),
    ],
    flag="Rejected by the owner at review. The record is retained; it is not a rule and is not applied.",
)

BEFORE_BODY = f"""
  <div class="s4d">
    <div class="s4d-ar__stage">
      <h4>Recorded adaptive designs</h4>
      <div class="cqr-designs">
        {INDEPENDENT}
        {FIXED_CORE}
        {PROPOSED}
      </div>
    </div>
  </div>
"""

AFTER_BODY = f"""
  <div class="s4d">
    <div class="s4d-ar__stage">
      <h4>Recorded adaptive designs</h4>

      <div class="cqr-group">
        <div class="cqr-group__head">
          <p class="cqr-group__title">Confirmed independent questions</p>
          <span class="cqr-group__count">1</span>
        </div>
        <p class="cqr-group__note">
          Independence is confirmed by the owner. These carry no conditional
          clauses and are never counted as adaptive rules.
        </p>
        <div class="cqr-designs">{INDEPENDENT}</div>
      </div>

      <details class="cqr-group cqr-group--collapsible" open>
        <summary>
          Governed fixed core — in force
          <span class="cqr-group__count">6</span>
        </summary>
        <p class="cqr-group__note">
          Routing that is already in force for every assessment. These records
          are not cloud-generated designs and are not editable from this page.
        </p>
        <div class="cqr-designs">{FIXED_CORE}</div>
      </details>

      <div class="cqr-group">
        <div class="cqr-group__head">
          <p class="cqr-group__title">Recorded but not in force</p>
          <span class="cqr-group__count">2</span>
        </div>
        <p class="cqr-group__note">
          A stored proposal, a rejected record or a superseded design. Nothing
          in this group affects the questionnaire as fielded.
        </p>
        <div class="cqr-designs">{PROPOSED}{REJECTED}</div>
      </div>
    </div>
  </div>
"""

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<link rel="stylesheet" href="{base}">
{extra}
<style>
  body {{
    margin: 0;
    padding: 22px;
    background: #eef2f7;
    font: 16px/1.5 system-ui, 'Segoe UI', sans-serif;
    width: 880px;
  }}
  .label {{
    font: 600 12px/1 system-ui, sans-serif;
    letter-spacing: .08em;
    text-transform: uppercase;
    color: #475569;
    margin: 0 0 10px;
  }}
  .s4d-ar__stage h4 {{ font-size: 16px; margin: 0 0 10px; }}
</style>
</head>
<body>
<p class="label">{label}</p>
{body}
</body>
</html>
"""

(OUT / "before.html").write_text(
    PAGE.format(
        title="Before",
        label="Before — as it rendered before the correction",
        base="before.css",
        extra="",
        body=BEFORE_BODY,
    ),
    encoding="utf-8",
)
# The "after" page links the stylesheet the production build actually shipped,
# not a copy, so the image cannot drift from what the application serves.
(OUT / "after.html").write_text(
    PAGE.format(
        title="After",
        label="After — shipped stylesheet",
        base="../../fyp_jaspr_web/build/jaspr/"
        "sitewise_stage4_question_development.css",
        extra="",
        body=AFTER_BODY,
    ),
    encoding="utf-8",
)
print("written")
