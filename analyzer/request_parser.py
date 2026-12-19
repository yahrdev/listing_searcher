"""First LLM step: the user's free text -> search criteria."""
from pydantic import BaseModel

from analyzer.request_prompt import build_request_message


def parse_request(provider, source, settings, user_text) -> BaseModel:
    """Free text -> criteria of the current source (source.criteria_model)."""
    result = provider.request_to_llm(content=build_request_message(user_text),
                                     model=settings.llm.simple_model,
                                     system=source.request_prompt,
                                     output_py_model=source.criteria_model,
                                     max_tokens=settings.llm.max_tokens)
    return result.parsed
