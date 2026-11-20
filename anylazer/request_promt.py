# anylazer/request_promt.py
# Builds the user message for parsing the request.
# The system prompt itself belongs to the source (source.request_prompt).


def build_request_message(user_text: str) -> list[dict]:
    text = f"<request>\n{user_text}\n</request>"
    return [{"type": "text", "text": text}]
