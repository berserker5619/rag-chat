import json


def sse(data: dict) -> str:
    """Format one Server-Sent Events `data:` frame."""
    return f"data: {json.dumps(data)}\n\n"
