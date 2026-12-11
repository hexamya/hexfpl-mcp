# Reliable workflows (phase 2)

Use get_next_fixture for named clubs and analyze_player_replacement for named outgoing players. Resolve_entity and get_clubs expose current catalog identity with explicit statuses and metadata. The next fixture tool defaults to the next FPL deadline round; use mode=next_chronological for the next published future kickoff.

The replacement tool retrieves a bounded evidence bundle, including per-match minutes/starts, full club identity and fixtures. Its automatic shortlist samples private forecast, published form, fixture opportunity and season minutes/points across all eligible catalog players. Explicit targets are preserved. Private projections are included when configured; absent values remain null, with no silent public fallback. Gross player-level xP gain versus hold and optional net gain after explicit hit points are not optimized squad gains. Optional bank and sale price establish list-price affordability only; squad membership, free transfers and club quota are not validated. Check evidence_status and forecast_status; even complete evidence does not establish a guaranteed start or transfer feasibility.

Set HEXFPL_WORKFLOW_LOGGING=1 to enable metadata-only logging of the four new workflows (tool name, status, duration). Default is off. No raw arguments, prompts, manager IDs, tokens, or results are emitted by this logger. This does not track model decisions, tools that were never called, or all legacy tools. Apply restricted access and retention to server logs.

The initial six cases in examples/workflow-evals.json use the synthetic catalog in tests/test_entities.py and tests/test_workflows.py. Collect actual model traces against that fixture, label final-answer groundedness by human review, then run:

    python scripts/score_workflow_evals.py examples/workflow-evals.json observations.json

The scorer accepts a recorded trace and checks matching arguments and expected identity/status on the same invocation. Explicitly authored alternatives are supported; unlisted equivalent paths can still fail. Supply the answer and a separate review object with reviewer, answer_sha256, entity_claims, evidence_claims and uncertainty (booleans for the three labels). The opt-in model runner and review workflow are documented in evaluation-protocol.md. No measured ChatGPT quality score is included; run a separate hosted-client evaluation before release. Never put real user conversations or private IDs into public fixtures.

Transfer evidence cannot be marked complete unless the published fixture inventory covers every ordered home/away club pair exactly once. Missing inventory downgrades evidence; a blank can be supported by a complete published inventory without unassigned fixtures. This is coverage validation, not a guarantee of upstream accuracy.
