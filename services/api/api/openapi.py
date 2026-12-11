"""Write the API's OpenAPI schema for the frontend: `uv run python -m api.openapi` → docs/openapi.json.

Generate TypeScript types from it with e.g. `npx openapi-typescript docs/openapi.json -o apps/web/lib/api-types.ts`.
CI checks the committed file is current."""

import json
import os
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[3] / "docs" / "openapi.json"


def schema() -> str:
    os.environ.setdefault("WAYFARE_ENV", "dev")  # importing the app reads settings; no secrets are needed for this
    from api.main import app

    return json.dumps(app.openapi(), indent=1, sort_keys=True) + "\n"


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        current = OUT.read_text() if OUT.exists() else ""
        if current != schema():
            sys.exit("docs/openapi.json is out of date: run `uv run python -m api.openapi`")
        print("docs/openapi.json is current")
    else:
        OUT.write_text(schema())
        print(f"wrote {OUT}")
