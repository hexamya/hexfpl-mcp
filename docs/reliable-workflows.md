# Reliable workflows (phase 2)

Use get_next_fixture for named clubs and analyze_player_replacement for named outgoing players. Resolve_entity and get_clubs expose current catalog identity with explicit statuses and metadata. The next fixture tool defaults to the next FPL deadline round, not the next chronological kickoff during a live round.

The replacement tool retrieves a bounded evidence bundle, including recent minutes/starts, full club identity and fixtures. It does not choose a transfer or guarantee budget feasibility. Fetch private projections separately if available. History failures remain explicit; missing data is not zero.

Set HEXFPL_WORKFLOW_LOGGING=1 to enable metadata-only logging of the four new workflows (tool name, status, duration). Default is off. No raw arguments, prompts, manager IDs, tokens, or results are emitted by this logger. This does not track model decisions, tools that were never called, or all legacy tools. Apply restricted access and retention to server logs.

The initial six cases in examples/workflow-evals.json use the synthetic catalog in tests/test_entities.py and tests/test_workflows.py. Collect actual model traces against that fixture, label final-answer groundedness by human review, then run:

    python scripts/score_workflow_evals.py examples/workflow-evals.json observations.json

The scorer checks recorded tool name, exact arguments, statuses, entity/opponent IDs and human-reviewed groundedness. Exact argument checks are deliberately strict and can penalize equivalent alternative tool sequences. No API model runner or measured ChatGPT quality score is included; run a separate hosted-client evaluation before release. Never put real user conversations or private IDs into public fixtures.
