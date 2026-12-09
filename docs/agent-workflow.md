# Assessment agent workflow

The main Codex chat acts as the **orchestrator**. It coordinates implementation and independent review according to the candidate's request. The candidate owns design decisions and final acceptance.

```mermaid
flowchart TD
    scope[Orchestrator confirms scope with candidate] --> work[Fresh worker implements and verifies]
    work --> review[Fresh independent reviewer checks diff and evidence]
    review --> decision{Any agreed corrections?}
    decision -->|Yes| fix[Same worker corrects and verifies]
    fix --> recheck[Same reviewer checks updated diff and evidence]
    recheck --> decision
    decision -->|No| present[Orchestrator presents changes and open findings]
    present --> accept[Candidate decides whether to accept]
    request[Candidate requests review of existing changes] --> inspect[Fresh independent reviewer checks changes against review criteria]
    inspect --> report[Orchestrator returns findings and evidence gaps to candidate]
```

## Orchestrator handoffs

For a **review-only request**, send the candidate's changes, review criteria, and available verification results directly to a fresh [independent_reviewer](../.codex/agents/independent_reviewer.toml). Return the reviewer's findings and any gaps in verification to the candidate.

For an **implementation request**, follow these steps.

1. Confirm the scope and acceptance criteria with the candidate. When a requirement leaves a design decision open, gather the relevant evidence and discuss the options with the candidate. The candidate decides the expected behavior.
2. For each independently reviewable implementation task, start a fresh [code_worker](../.codex/agents/code_worker.toml) with the requirement, the candidate's decisions, the scope, and the acceptance criteria. When the task depends on earlier work, point the worker to the relevant files and summarize the verified behavior and any unresolved issues. Keep the same worker for follow-up checks and corrections within that scope. The worker returns the changes and verification results.
3. Give a fresh [independent_reviewer](../.codex/agents/independent_reviewer.toml) the original requirement, the candidate’s design decisions, the review scope, the acceptance criteria, the diff, and the worker’s verification results. Keep the files under review stable until the reviewer returns findings. Route agreed corrections back to the worker, then give the reviewer the updated diff and the new verification results for the affected behavior.
4. Present the changes and any open findings to the candidate for review.
5. If the work has a plan, follow the [plan archive instructions](plans/README.md#archiving-a-plan) once all work covered by the plan is complete, verified, and independently reviewed, and the candidate gives final acceptance of the plan's implementation.
