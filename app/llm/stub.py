
def analyze_evidence(evidence: dict) -> dict:
    """
    Deterministic offline provider.
    This is a development fallback, not an actual LLM response.
    """

    category = evidence["category"]

    assessments = {
        "database_connectivity": (
            "The application appears unable to establish a database connection.",
            0.70,
        ),
        "missing_dependency": (
            "The application appears to be missing a required dependency or import.",
            0.75,
        ),
        "authentication": (
            "The request appears to be failing authentication or authorization checks.",
            0.65,
        ),
        "resource_exhaustion": (
            "The application may be exhausting an operating-system or runtime resource.",
            0.65,
        ),
        "application_runtime": (
            "The application appears to have encountered a runtime exception.",
            0.65,
        ),
        "upstream_service": (
            "An HTTP service or upstream dependency appears to be failing.",
            0.65,
        ),
        "unknown": (
            "There is insufficient evidence to determine the root cause.",
            0.20,
        ),
    }

    root_cause, confidence = assessments[category]

    return {
        "likely_root_cause": root_cause,
        "confidence": confidence,
        "reasoning": (
            f"Classification: {evidence['summary']}. "
            f"Observed error: {evidence['error_line']}"
        ),
        "recommended_actions": [
            evidence["next_check"],
            "Collect surrounding application logs and relevant configuration.",
            "Reproduce the failure before attempting a code change.",
        ],
    }