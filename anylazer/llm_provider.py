from abc import ABC, abstractmethod
import anthropic
from anthropic import transform_schema
from pydantic import BaseModel, ValidationError
from shared.models import LLMResponse
from shared.errors import ConfigError, LLMUnavailable, LLMError, LLMBadAnswer

class LLMProvider(ABC):

    def __init__(self, settings):
        self._settings = settings

    @abstractmethod
    def request_to_LLM(model: str,
                        max_tokens: int,
                        messages: list[dict]): ...
                        


class AnthropicProvider(LLMProvider):
    def request_to_LLM(self, content,
                   model: str = "claude-haiku-5-5",
                   max_tokens: int = 300,
                   system: str | list[dict] | None = None,
                   tools: list[dict] | None = None,
                   tool_choice: dict | None = None,
                   output_config: dict | None = None,
                   thinking: dict | None = None,
                   stop_sequences: list[str] | None = None,
                   metadata: dict | None = None,
                   service_tier: str | None = None,
                   cache_control: dict | None = None,
                   output_py_model: BaseModel | None = None):
        """Send one request to the model.
        system / tools / thinking ...: passed to the API as is, only if set.
        output_py_model: Pydantic model; the answer is parsed into it (response.parsed).
        """
        client = anthropic.Anthropic(api_key=self._settings.anthropic_api_key)   # from ANTHROPIC_API_KEY in .env

        # required parameters
        params = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": self.user_message(content),
        }

        # optional parameters
        optional = {
            "system": system,
            "tools": tools,
            "tool_choice": tool_choice,
            "output_config": output_config or self.output_json_config(output_py_model),
            "thinking": thinking,
            "stop_sequences": stop_sequences,
            "metadata": metadata,
            "service_tier": service_tier,
            "cache_control": cache_control,
        }
        for name, value in optional.items():
            if value is not None:          # pass only what is set
                params[name] = value
        try:
            response = client.messages.create(**params)
        except anthropic.APIConnectionError as e:
            raise LLMUnavailable("Cannot connect to Claude API") from e
        except anthropic.RateLimitError as e:
            raise LLMUnavailable("Claude API rate limit reached, try again later") from e
        except anthropic.InternalServerError as e:
            raise LLMUnavailable(f"Claude API is unavailable (HTTP {e.status_code})") from e
        except anthropic.AuthenticationError as e:
            raise ConfigError("Invalid Anthropic API key") from e
        except anthropic.NotFoundError as e:
            raise ConfigError(f"Model not found: {model}") from e
        except anthropic.BadRequestError as e:
            raise LLMError(f"Bad request to Claude API: {e.message}") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"Claude API error (HTTP {e.status_code}): {e.message}") from e
        return self._parse_response(response, output_py_model)

    def _parse_response(self, response, output_py_model=None) -> LLMResponse:

        """
        Convert a raw Anthropic Message into an LLMResponse.

        Returns LLMResponse with:
        text          all text blocks of the answer joined into one string
        parsed        parsed Pydantic object (only if output_py_model was given and the JSON is valid)
        tool_calls    list of tool calls the model made: [{"id", "name", "input"}]
        stop_reason   why the model stopped (end_turn, max_tokens, tool_use, refusal, ...)
        input_tokens  tokens sent
        output_tokens tokens generated
        error         problem description, or None if everything is fine
        """

        result = LLMResponse(
            stop_reason=response.stop_reason,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )

        # read blocks by type, never by position
        for block in response.content:
            if block.type == "text":
                result.text += block.text
            elif block.type == "tool_use":
                result.tool_calls.append(
                    {"id": block.id, "name": block.name, "input": block.input}
                )
            # other block types (e.g. "thinking") are ignored here

        # problems that make the answer unusable
        if response.stop_reason == "max_tokens":
            raise LLMBadAnswer("Answer was cut off by max_tokens")
        elif response.stop_reason == "refusal":
            raise LLMBadAnswer("Model refused to answer")
            
        if output_py_model and not result.text:
            raise LLMBadAnswer("Model returned an empty answer")


        # JSON mode: parse only if we asked for it and the answer is complete
    
        if output_py_model and result.text and not result.error:
            try:
                result.parsed = output_py_model.model_validate_json(result.text)
                    
            except ValidationError as e:
                result.error = f"invalid JSON: {e}"
                raise LLMBadAnswer(f"Model returned invalid JSON: {e}") from e

        return result




    def user_message(self, content):
        return[{"role": "user", "content": content}]

    def output_json_config(self, py_model):
        if py_model:
            return {
                    "format": {
                        "type": "json_schema",
                        "schema": transform_schema(py_model.model_json_schema()),
                    }}


def get_provider(name: str):
    LLMs = {"Anthropic": AnthropicProvider}
    LLMclass = LLMs.get(name)
    if not LLMclass:
        raise ConfigError(f"The provider {name} is not implemented")
    return LLMclass



