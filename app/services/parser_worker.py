"""One-file parser subprocess entry point used to enforce a hard timeout."""

from __future__ import annotations

import json
import sys

from app.schemas import Document
from app.services.parser_service import ParserService


def main() -> None:
    parser = ParserService()
    for line in sys.stdin:
        try:
            document = Document.model_validate_json(line)
            parsed = parser.parse_document(document)
            response = {"document": parsed.model_dump(mode="json")}
        except Exception as exc:
            response = {"error": type(exc).__name__}
        sys.stdout.write(json.dumps(response, separators=(",", ":")) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
