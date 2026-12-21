# Twiggy Genie --- Antigravity Documentation Pack

## Documents

1.  `01_PRODUCT_REQUIREMENTS.md` --- vision, mandatory deliverables,
    requirements and bonus scope.
2.  `02_AGENT_RULES_REPO_GUIDE.md` --- Antigravity instructions, repo
    structure, coding/security rules.
3.  `03_ARCHITECTURE_DESIGN.md` --- component boundaries, flows, data
    model, security and deployment.
4.  `04_DATA_API_CONTRACTS.md` --- dataset, exact evaluation-token
    contract, REST proposals and MCP tools.
5.  `05_TASK_IMPLEMENTATION_PLAN.md` --- milestones, acceptance criteria
    and Antigravity prompt.
6.  `06_DECISION_LOG.md` --- accepted decisions and open questions.

## Use with Antigravity

Keep these files in the repository's `docs/` directory. Ask Antigravity
to read the PRD, Agent Rules, Architecture and Contracts before each
task. Give it one task at a time from the implementation plan. Review
the diff and test output before accepting changes. Record architecture
changes in the Decision Log.

**Important:** This is an implementation baseline, not a replacement for
the official buildathon brief. Exact official contracts take precedence.
Proposed REST routes and implementation choices should be validated
during coding.
