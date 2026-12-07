"""Grounded answer generation: passages + question -> validated LLMAnswer."""
from langchain_core.language_models import BaseChatModel

from backend.schemas.comparison import LLMComparison
from backend.schemas.response import LLMAnswer
from llm.gemini_client import get_chat_model
from llm.prompt_manager import build_comparison_messages, build_qa_messages
from retrieval.vector_store import RetrievedChunk


class LLMOutputError(RuntimeError):
    """The model did not return output matching the LLMAnswer schema."""


class AnswerGenerator:
    def __init__(self, llm: BaseChatModel | None = None):
        self._llm = llm
        self._structured = None
        self._structured_compare = None

    @property
    def structured_llm(self):
        if self._structured is None:
            self._structured = (self._llm or get_chat_model()).with_structured_output(LLMAnswer)
        return self._structured

    def generate(
        self, question: str, chunks: list[RetrievedChunk], version_notes: list[str] | None = None
    ) -> LLMAnswer:
        result = self.structured_llm.invoke(build_qa_messages(question, chunks, version_notes))
        if not isinstance(result, LLMAnswer):
            raise LLMOutputError(f"Expected LLMAnswer, got {type(result).__name__}")
        return result

    def compare(
        self,
        topic: str,
        doc_a_label: str,
        chunks_a: list[RetrievedChunk],
        doc_b_label: str,
        chunks_b: list[RetrievedChunk],
        version_note: str | None = None,
    ) -> LLMComparison:
        if self._structured_compare is None:
            self._structured_compare = (self._llm or get_chat_model()).with_structured_output(LLMComparison)
        messages = build_comparison_messages(topic, doc_a_label, chunks_a, doc_b_label, chunks_b, version_note)
        result = self._structured_compare.invoke(messages)
        if not isinstance(result, LLMComparison):
            raise LLMOutputError(f"Expected LLMComparison, got {type(result).__name__}")
        return result
