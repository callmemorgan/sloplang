# Sloplang maintainer sessions

These preferences apply to the maintainer's own agent sessions. Contributors
can use their preferred tools without a model subscription.

Use Antigravity for all Gemini 4 Neon requests.

## Finishing a milestone

Unless the maintainer asks otherwise, run the relevant checks, commit only
that milestone's changes, and push the commit directly to `main`. Make sure
the commit is on `origin/main` before starting the next milestone.

## Copywriting

For Sloplang explanations, summaries, and docs, the main agent drafts the
material and checks its technical accuracy, then asks Gemini 4 Neon on Medium
for a final wording pass in plain, friendly English. Only the main agent
requests this pass. The copywriter keeps technical facts, caveats, code, and
commands intact.

During work on Slop's token efficiency, share an updated graphic at meaningful
milestones. Keep whole-source counts, language-only comparisons and editing
costs separate.
