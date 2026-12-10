"""LLM providers. The rest of the project works only with LLMProvider and LLMResponse."""
from abc import ABC, abstractmethod

import anthropic
from anthropic import transform_schema
from pydantic import BaseModel, ValidationError

from shared.errors import ConfigError, LLMBadAnswerError, LLMError, LLMUnavailableError
from shared.models import LLMResponse


class LLMProvider(ABC):

    def __init__(self, settings):
        self._settings = settings

    @abstractmethod
    def request_to_llm(self, content,
                       model: str,
                       max_tokens: int,
                       system: str | list[dict] | None = None,
                       output_py_model: type[BaseModel] | None = None) -> LLMResponse:
        """Send one request to the model and return its answer."""


class AnthropicProvider(LLMProvider):

    def request_to_llm(self, content,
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
                       output_py_model: type[BaseModel] | None = None) -> LLMResponse:
        """Send one request to Claude.

        system, tools, thinking, ...: passed to the API as they are, only if set.
        output_py_model: a Pydantic model; the JSON answer is parsed into it (response.parsed).
        Raises LLMUnavailableError, LLMBadAnswerError, LLMError or ConfigError.
        """
        client = anthropic.Anthropic(api_key=self._settings.anthropic_api_key)

        params = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": self.user_message(content),
        }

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
            if value is not None:
                params[name] = value

        try:
            response = client.messages.create(**params)
        except anthropic.APIConnectionError as e:
            raise LLMUnavailableError("Cannot connect to Claude API") from e
        except anthropic.RateLimitError as e:
            raise LLMUnavailableError("Claude API rate limit reached, try again later") from e
        except anthropic.InternalServerError as e:
            raise LLMUnavailableError(f"Claude API is unavailable (HTTP {e.status_code})") from e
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
        """Convert a raw Anthropic Message into an LLMResponse.

        text          all text blocks of the answer joined into one string
        parsed        the Pydantic object (only if output_py_model was given)
        tool_calls    tool calls of the model: [{"id", "name", "input"}]
        stop_reason   why the model stopped (end_turn, max_tokens, tool_use, refusal, ...)
        input_tokens  tokens sent
        output_tokens tokens generated
        """
        result = LLMResponse(
            stop_reason=response.stop_reason,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )

        # read blocks by their type, never by their position
        for block in response.content:
            if block.type == "text":
                result.text += block.text
            elif block.type == "tool_use":
                result.tool_calls.append(
                    {"id": block.id, "name": block.name, "input": block.input}
                )
            # other block types (e.g. "thinking") are not used

        if response.stop_reason == "max_tokens":
            raise LLMBadAnswerError("Answer was cut off by max_tokens")
        elif response.stop_reason == "refusal":
            raise LLMBadAnswerError("Model refused to answer")

        if output_py_model and not result.text:
            raise LLMBadAnswerError("Model returned an empty answer")

        if output_py_model and result.text and not result.error:
            try:
                result.parsed = output_py_model.model_validate_json(result.text)
            except ValidationError as e:
                result.error = f"invalid JSON: {e}"
                raise LLMBadAnswerError(f"Model returned invalid JSON: {e}") from e

        return result

    def user_message(self, content):
        return [{"role": "user", "content": content}]

    def output_json_config(self, py_model):
        """Ask the API for JSON that follows the schema of py_model (structured outputs)."""
        if py_model:
            return {
                "format": {
                    "type": "json_schema",
                    "schema": transform_schema(py_model.model_json_schema()),
                }
            }


def get_provider(name: str):
    """Provider class by its name in config (settings.llm.provider)."""
    providers = {"Anthropic": AnthropicProvider}
    provider_class = providers.get(name)
    if not provider_class:
        raise ConfigError(f"The provider {name} is not implemented")
    return provider_class
