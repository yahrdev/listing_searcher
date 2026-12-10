"""User message for parsing the user's request into criteria.

The system prompt is not here: every source has its own (source.request_prompt).
"""


def build_request_message(user_text: str) -> list[dict]:
    text = f"<request>\n{user_text}\n</request>"
    return [{"type": "text", "text": text}]
