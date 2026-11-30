import re


def tokenize(text: str) -> list:
    """Lowercase word tokenizer used for BM25 indexing and querying."""
    return re.findall(r'\w+', text.lower())
