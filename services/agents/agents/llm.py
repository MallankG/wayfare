"""LLM access. One method: structured output into a Pydantic model.

Open-weight models on Groq (gpt-oss-120b / gpt-oss-20b) via its OpenAI-compatible API.
Nodes depend on the `LLM` protocol, so tests inject a fake and nothing else changes.
"""

from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel, SecretStr

from agents.config import Settings

T = TypeVar("T", bound=BaseModel)
Size = Literal["large", "small"]


class LLMError(RuntimeError):
    pass


class LLM(Protocol):
    async def structured(self, size: Size, schema: type[T], system: str, user: str) -> T: ...


class GroqLLM:
    def __init__(self, settings: Settings) -> None:
        if not settings.groq_api_key:
            raise LLMError("GROQ_API_KEY is not set (see .env.example)")
        from langchain_groq import ChatGroq

        self._models = {
            size: ChatGroq(
                model=name,
                api_key=SecretStr(settings.groq_api_key),
                temperature=0.3,
                max_retries=2,
                max_tokens=settings.max_tokens,  # bounds one call's cost against the free tier's tokens/minute
                timeout=120,
            )
            for size, name in (("large", settings.model_large), ("small", settings.model_small))
        }
        self.tokens = {"input": 0, "output": 0}

    async def structured(self, size: Size, schema: type[T], system: str, user: str) -> T:
        runnable = self._models[size].with_structured_output(schema, method="json_schema", include_raw=True)
        out = await runnable.ainvoke([("system", system), ("human", user)])
        assert isinstance(out, dict)
        usage = getattr(out.get("raw"), "usage_metadata", None) or {}
        self.tokens["input"] += usage.get("input_tokens", 0)
        self.tokens["output"] += usage.get("output_tokens", 0)
        if out.get("parsing_error") or out.get("parsed") is None:
            raise LLMError(f"{schema.__name__}: model output did not match the schema: {out.get('parsing_error')}")
        parsed = out["parsed"]
        assert isinstance(parsed, schema)
        return parsed
