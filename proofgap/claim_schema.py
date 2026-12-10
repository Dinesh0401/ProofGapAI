"""Conservative structured decomposition; no invented natural-language facts."""
def decompose(output, allowed_conditions):
    if not isinstance(output, dict) or set(output) != {"claims"} or not isinstance(output["claims"], list):
        raise ValueError("Expected structured claims")
    claims = output["claims"]
    if not claims or len(claims)>32:
        raise ValueError("Invalid claim count")
    result = {}
    for claim in claims:
        if not isinstance(claim, dict) or set(claim)!={"condition","satisfied"}:
            raise ValueError("Invalid claim")
        condition = claim["condition"]
        if not isinstance(condition,str) or condition not in allowed_conditions or condition in result or type(claim["satisfied"]) is not bool:
            raise ValueError("Unknown or duplicate condition")
        result[condition] = claim["satisfied"]
    return result
