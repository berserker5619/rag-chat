import json

with open('failed_chunks.json', 'r', encoding='utf-8') as f:
    failed = json.load(f)

for chunk in failed:
    words  = len(chunk['text'].split())
    chars  = len(chunk['text'])
    tokens = int(chars / 4)  # rough estimate

    print(f"\nID     : {chunk['id']}")
    print(f"Source : {chunk['source']}")
    print(f"Words  : {words}")
    print(f"Chars  : {chars}")
    print(f"Tokens : ~{tokens}")
    print(f"Preview: {chunk['text'][:100]}...")