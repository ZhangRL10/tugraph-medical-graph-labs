"""Escalate only underdetermined in-scope questions. No per-question exception list."""
from auto_qa import answer


def adaptive_answer(db, question, interactive=True):
    attempt = answer(db, question, mode="cues_only", interactive=interactive)
    if attempt["status"] != "abstain":
        return dict(attempt, route="rule")
    # A missing/ambiguous anchor or the scope policy returns a reason, not an
    # ambiguous intent. Never override a refusal or infer a fact from a missing row.
    if attempt.get("intent") != "unsupported" or attempt.get("reason"):
        return dict(attempt, route="blocked")
    result = answer(db, question, mode="semantic", interactive=interactive)
    return dict(result, route="model")
