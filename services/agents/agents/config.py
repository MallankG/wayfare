"""Runtime settings, read once from the environment (see .env.example)."""

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass(frozen=True)
class Settings:
    groq_api_key: str = field(default_factory=lambda: _env("GROQ_API_KEY"))
    model_large: str = field(default_factory=lambda: _env("MODEL_LARGE", "openai/gpt-oss-120b"))
    model_small: str = field(default_factory=lambda: _env("MODEL_SMALL", "openai/gpt-oss-20b"))
    # per LLM call, reasoning included; gpt-oss thinks before answering, so leave room. Bounds a runaway call.
    max_tokens: int = field(default_factory=lambda: int(_env("MODEL_MAX_TOKENS", "16384")))
    duffel_api_key: str = field(default_factory=lambda: _env("DUFFEL_API_KEY"))
    liteapi_api_key: str = field(default_factory=lambda: _env("LITEAPI_API_KEY"))
    # Public OSM services ask for a contact in the User-Agent. Set WAYFARE_CONTACT before real use.
    contact: str = field(default_factory=lambda: _env("WAYFARE_CONTACT", "dev"))
    photon_url: str = field(default_factory=lambda: _env("PHOTON_URL", "https://photon.komoot.io"))
    overpass_url: str = field(
        default_factory=lambda: _env(
            "OVERPASS_URL",
            "https://overpass-api.de/api/interpreter,https://overpass.private.coffee/api/interpreter,"
            "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
        )
    )
    valhalla_url: str = field(default_factory=lambda: _env("VALHALLA_URL", "https://valhalla1.openstreetmap.de"))
    transitous_url: str = field(default_factory=lambda: _env("TRANSITOUS_URL", "https://api.transitous.org"))
    cache_path: Path = field(
        default_factory=lambda: Path(
            _env("WAYFARE_CACHE", str(Path.home() / ".cache/wayfare/http.sqlite"))
        ).expanduser()
    )

    @property
    def user_agent(self) -> str:
        return f"Wayfare/0.1 ({self.contact})"
