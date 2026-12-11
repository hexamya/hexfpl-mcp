# Multilingual alias and model evaluation (phase 3)

The expanded curated alias set maps names to names, never to fixed player IDs
or historical club memberships. The live catalog is authoritative. This is
not general transliteration or fuzzy matching: unknown names must remain
unresolved. Persian spellings vary; additions require regression cases.

The checked-in synthetic bundle in examples/alias-evals.json contains 252
curated expected-ID cases for named players, fixtures and unknown/ambiguous
requests. All synthetic IDs, club assignments and fixture dates are fictional.
Never use these expectations to score actual live FPL facts.

Run deterministic offline tests with pytest. For a real model API experiment:

    python -m hexfpl_mcp.alias_eval
    python -m hexfpl_mcp.alias_eval --run --model YOUR_MODEL --limit 10 --output alias-eval-results.json

The first command is a dry run. The second requires OPENAI_API_KEY and makes
billable requests (up to four per case), subject to account availability and
model compatibility. The default limit is ten; use --offset to continue.
No key is stored, no live FPL data is sent. The harness advertises the 50 real public HTTP tool schemas and production
instructions, but executes only seven explicitly supported tools over synthetic
data. Unsupported tools report fixture_not_supported. It cannot reproduce
ChatGPT hosted orchestration or measure every tool's implementation. Correct
entity/status and faithful arguments must occur in the same invocation.
Explicitly authored alternative arguments are accepted; unlisted alternatives
may still be penalized. Final-answer groundedness is separately reviewed by a
human, not inferred from tool success. See evaluation-protocol.md for the
review JSON format and the separate public adversarial regression set. No real
model accuracy is claimed until a run is recorded.

Review results locally; do not commit raw production user prompts or secrets.
