"""Shared wording for every question the skill puts to the user (Modules 10 and 11)."""

from __future__ import annotations

# Each decision is its own question; separate questions may be asked together.
SEPARATE_QUESTIONS = (
    "Ask each listed question as a separate question, in question_order: never merge two decisions into one "
    "question or one option (for example 'tree level + no SU(3) breaking'), and never skip one, even when an "
    "answer seems implied; a pre-answer is offered as the recommended option, not assumed. Separate questions "
    "may be asked together (AskUserQuestion takes up to four per call) and their answers submitted together."
)

# AskUserQuestion shows at most four buttons; a longer option list stays complete in the question text.
MANY_OPTIONS = (
    "When a question has more than four options, list every option with its number in the question text, "
    "give the recommended option and the next most relevant ones as the buttons, and accept a typed option "
    "number (or the user's own value) in the answer box."
)

# Question widgets show plain text: formulas there are Unicode, never LaTeX.
UNICODE_FORMULAS = (
    "Question text, headers, labels and descriptions are plain text (AskUserQuestion renders neither LaTeX nor "
    "Markdown): write every formula there in Unicode, e.g. Λc⁺ → pK⁻π⁺, Ξc⁰ → Ξ⁻π⁺, Kₛ⁰, η′, "
    "(6.61 ± 0.11 ± 0.12)×10⁻², −0.22 ± 0.12 (parentheses only before a power of ten), α, β, γ, θₚ = −11.3°, "
    "never $...$, backslash commands, ^ or _; a formula too "
    "complex for Unicode goes in LaTeX in the chat message before the question."
)

# The free-input option, worded the same in every question that accepts the user's own value.
OWN_VALUE_LABEL = "Enter my own value"
OWN_VALUE_HINT = "type the value ± uncertainty (with its unit) in the answer box"
OWN_VALUE_RULE = (
    f"Offer the user's own value as the last option, worded exactly '{OWN_VALUE_LABEL}' with the hint "
    f"'{OWN_VALUE_HINT}'; on Claude Code the AskUserQuestion free-text answer is that box."
)
