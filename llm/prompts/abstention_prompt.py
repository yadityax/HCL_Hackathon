"""User-facing messages for answers the system declines to give (FR-06)."""

ABSTAIN_MESSAGE = (
    "The available documents do not contain enough information to answer this question. "
    "Please check with the relevant policy owner."
)

NO_ACCESSIBLE_DOCUMENTS = "No documents you are allowed to access matched this question."

LOW_DENSE_SCORE = (
    "No passage was relevant enough (best match {score:.2f} is below the confidence threshold {threshold:.2f})."
)

LOW_RERANK_SCORE = (
    "The closest passages do not appear to address this question "
    "(best relevance {score:.2f} is below the threshold {threshold:.2f})."
)

UNLINKED_ANSWER = "The generated answer could not be linked to any retrieved passage."

INFERRED_ANSWER = (
    "The passages describe related rules, but do not explicitly state the answer to this question."
)

UNVERIFIED_QUOTES = "None of the quotes in the generated answer could be found in the cited passages."

ERROR_MESSAGE = "The answer could not be generated because of a temporary error. Please try again."
