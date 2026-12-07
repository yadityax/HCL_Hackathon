"""Faithfulness: is every claim in the answer supported by the cited passages?

Two measures:
- numeric_grounding (deterministic, always on): every number / amount in the answer must
  appear in the text of a cited passage. Policy answers hinge on numbers (days, amounts,
  percentages), so an invented or altered number is the most damaging hallucination.
- llm_judge (optional, --judge): a second LLM call lists the answer's factual claims and
  marks each as supported or not by the cited passages.
"""
import re

from pydantic import BaseModel, Field

from evaluation.matching import normalize

_NUMBER = re.compile(r"\d+(?:\.\d+)?%?")
# version / section / clause numbers are labels, not claims
_LABEL = re.compile(r"\b(?:v|version|section|sec\.?|clause|chapter|page|p\.)\s*\d+(?:\.\d+)*", re.IGNORECASE)
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def answer_numbers(answer: str) -> set[str]:
    text = _DATE.sub(" ", _LABEL.sub(" ", normalize(answer)))
    return set(_NUMBER.findall(text))


def numeric_grounding(answer: str, cited_texts: list[str], cited_labels: list[str] | None = None) -> float | None:
    """Share of numbers in the answer found in the cited passages; None if the answer has none.

    Citation labels (document titles such as "IRS Publication 463") count as evidence, so
    numbers that are part of a cited document's name are not flagged.
    """
    numbers = answer_numbers(answer)
    if not numbers:
        return None
    evidence = normalize(" ".join(cited_texts + (cited_labels or [])))
    evidence_numbers = set(_NUMBER.findall(evidence))
    return sum(1 for n in numbers if n in evidence_numbers) / len(numbers)


class JudgeVerdict(BaseModel):
    claims: list[str] = Field(description="Each distinct factual claim made in the answer.")
    unsupported: list[str] = Field(
        default_factory=list, description="Claims that the passages do not explicitly support."
    )


JUDGE_PROMPT = """You check whether an answer is fully supported by source passages.
List every distinct factual claim in the ANSWER. Then list the claims that the PASSAGES do not explicitly support.
Do not use outside knowledge.

ANSWER:
{answer}

PASSAGES:
{passages}"""


def llm_judge_faithfulness(llm, answer: str, cited_texts: list[str]) -> float | None:
    """Supported-claim ratio according to an LLM judge (None if no claims)."""
    judge = llm.with_structured_output(JudgeVerdict)
    verdict = judge.invoke(JUDGE_PROMPT.format(answer=answer, passages="\n---\n".join(cited_texts)))
    if not verdict.claims:
        return None
    return 1 - len(verdict.unsupported) / len(verdict.claims)
