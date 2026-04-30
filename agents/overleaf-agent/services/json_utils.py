import json


def _repair_json_text(payload: str) -> str:
    # Remove trailing commas before closing delimiters.
    payload = payload.replace("\r\n", "\n")
    payload = _escape_newlines_inside_strings(payload)
    payload = _remove_trailing_commas(payload)
    return payload


def _escape_newlines_inside_strings(payload: str) -> str:
    out = []
    in_string = False

    for ch in payload:
        if ch == '"':
            in_string = not in_string
            out.append(ch)
            continue

        if ch == "\\" and in_string:
            out.append("\\\\")
            continue

        if ch == "\n" and in_string:
            out.append("\\n")
            continue

        if ch == "\r" and in_string:
            continue

        out.append(ch)

    return "".join(out)


def _remove_trailing_commas(payload: str) -> str:
    # Remove commas before } or ] that frequently appear in model output.
    while True:
        updated = payload.replace(",}", "}").replace(",]", "]")
        if updated == payload:
            return payload
        payload = updated


def extract_json_object(text: str) -> dict:
    """Extract and parse a JSON object from mixed model output."""
    cleaned = text.strip()

    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:].strip()

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("Model response did not contain valid JSON object.")

    payload = cleaned[start : end + 1]
    try:
        return json.loads(payload)
    except json.JSONDecodeError:
        repaired = _repair_json_text(payload)
        return json.loads(repaired)


def extract_json_array(text: str) -> list:
    """Extract and parse a JSON array from mixed model output."""
    cleaned = text.strip()

    # Strip markdown code fences
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        lines = [l for l in lines if not l.strip().startswith("```")]
        cleaned = "\n".join(lines).strip()

    # Find outermost array
    start = cleaned.find("[")
    end = cleaned.rfind("]")
    if start == -1 or end == -1:
        # Maybe model returned an object with a findings key
        try:
            obj = extract_json_object(cleaned)
            for key in ("findings", "comments", "results"):
                if isinstance(obj.get(key), list):
                    return obj[key]
        except Exception:
            pass
        raise ValueError("Model response did not contain a JSON array.")

    payload = cleaned[start : end + 1]
    try:
        return json.loads(payload)
    except json.JSONDecodeError:
        repaired = _repair_json_text(payload)
        return json.loads(repaired)
