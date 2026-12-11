"""JSON schemas and a schema assertion helper for /translate responses."""
import jsonschema

SUCCESS_SCHEMA = {
    "type": "object",
    "properties": {"translatedText": {"type": "string"}},
    "required": ["translatedText"],
}

BATCH_SUCCESS_SCHEMA = {
    "type": "object",
    "properties": {
        "translatedText": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["translatedText"],
}

ERROR_SCHEMA = {
    "type": "object",
    "properties": {"error": {"type": "string"}},
    "required": ["error"],
}


def assert_schema(resp, schema):
    """Parse the response body as JSON and validate it against schema."""
    try:
        body = resp.json()
    except ValueError:
        raise AssertionError(
            f"Response (HTTP {resp.status_code}) is not JSON: {resp.text[:200]!r}"
        )
    try:
        jsonschema.validate(body, schema)
    except jsonschema.ValidationError as exc:
        raise AssertionError(
            f"Response (HTTP {resp.status_code}) does not match schema: {exc.message}"
        ) from None
    return body
