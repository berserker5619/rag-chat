import chromadb
import ollama
from config import (
    EMBEDDING_MODEL, CHAT_MODEL,
    CHROMA_DIR, COLLECTION_NAME, TOP_K
)

# ─── Setup ─────────────────────────────────────────────────────────────────

def setup():
    print(f"  Loading ChromaDB from : {CHROMA_DIR}")
    print(f"  Collection name       : {COLLECTION_NAME}")
    print(f"  Embedding model       : {EMBEDDING_MODEL}")
    print(f"  Chat model            : {CHAT_MODEL}")
    print(f"  Top K results         : {TOP_K}")

    client     = chromadb.PersistentClient(path=CHROMA_DIR)
    collection = client.get_collection(name=COLLECTION_NAME)
    count      = collection.count()

    if count == 0:
        raise Exception("Collection is empty — run build_index.py first!")

    print(f"  ✅ Loaded {count} chunks\n")
    return collection

# ─── Retrieve relevant chunks ──────────────────────────────────────────────

def retrieve(collection, question):
    # Embed the question
    response = ollama.embeddings(
        model=EMBEDDING_MODEL,
        prompt=question
    )

    # Search ChromaDB
    results = collection.query(
        query_embeddings=[response['embedding']],
        n_results=TOP_K,
        include=['documents', 'metadatas', 'distances']
    )

    chunks    = results['documents'][0]
    sources   = [m['source'] for m in results['metadatas'][0]]
    distances = results['distances'][0]

    return chunks, sources, distances

# ─── Build prompt ──────────────────────────────────────────────────────────

def build_prompt(question, chunks, sources, history):
    # Build context with sources
    context = '\n\n'.join([
        f"[Source: {source}]\n{chunk}"
        for chunk, source in zip(chunks, sources)
    ])

    # Build conversation history
    history_text = ""
    if history:
        history_text = "\nConversation so far:\n"
        history_text += "\n".join([
            f"User: {h['question']}\nAssistant: {h['answer']}"
            for h in history[-3:]
        ])
        history_text += "\n"

    return f"""You are an expert on the One Piece manga and anime series.
Answer questions based ONLY on the context provided below.
If the answer is not in the context, say "I don't have enough information about that in my One Piece knowledge base."
Be detailed and accurate. Use character names, arc names, and specific details from the context.
{history_text}
Context:
{context}

Question: {question}

Answer:"""

# ─── Stream response ───────────────────────────────────────────────────────

def ask(collection, question, history):
    print("\nSearching knowledge base...", end='\r')

    # Retrieve relevant chunks
    chunks, sources, distances = retrieve(collection, question)

    # Build prompt
    prompt = build_prompt(question, chunks, sources, history)

    # Stream response
    print("                          ", end='\r')  # clear line
    print("\n🏴‍☠️  ", end='', flush=True)

    full_response = ""

    try:
        stream = ollama.generate(
            model=CHAT_MODEL,
            prompt=prompt,
            stream=True,
            options={
                "temperature": 0.3,
                "top_p"      : 0.9,
                "num_ctx"    : 4096,
            }
        )

        for chunk in stream:
            token = chunk.get('response', '')
            print(token, end='', flush=True)
            full_response += token

    except Exception as e:
        print(f"\n❌ Generation error: {e}")
        return ""

    print("\n")

    # Show sources
    unique_sources = list(dict.fromkeys(sources))
    print(f"📚 Sources: {', '.join(unique_sources[:3])}\n")

    return full_response

# ─── Main chat loop ────────────────────────────────────────────────────────

def main():
    print("=" * 60)
    print("  🏴‍☠️  One Piece Expert AI")
    print("  Powered by local RAG — zero cost, fully private")
    print("  Type 'exit' to quit | 'clear' to reset history")
    print("  Type 'stats' for index info")
    print("=" * 60 + "\n")

    # Setup ChromaDB
    try:
        collection = setup()
    except Exception as e:
        print(f"\n❌ Startup failed: {e}")
        print(f"   CHROMA_DIR      : {CHROMA_DIR}")
        print(f"   COLLECTION_NAME : {COLLECTION_NAME}")
        print("\nTroubleshooting:")
        print("  1. Make sure build_index.py completed successfully")
        print("  2. Check that onepiece_chroma_db folder exists")
        print("  3. Run: python build_index.py")
        return

    # Chat loop
    history = []

    while True:
        try:
            question = input("You: ").strip()
        except KeyboardInterrupt:
            print("\n\nBye! 🏴‍☠️")
            break

        if not question:
            continue

        if question.lower() == 'exit':
            print("\nBye! 🏴‍☠️")
            break

        if question.lower() == 'clear':
            history = []
            print("✅ Conversation history cleared\n")
            continue

        if question.lower() == 'stats':
            print(f"\n📊 Chunks indexed : {collection.count()}")
            print(f"💬 History length : {len(history)}")
            print(f"🤖 Chat model     : {CHAT_MODEL}")
            print(f"🔍 Embed model    : {EMBEDDING_MODEL}\n")
            continue

        # Get answer
        answer = ask(collection, question, history)

        if answer:
            # Save to history
            history.append({
                "question": question,
                "answer"  : answer
            })

if __name__ == "__main__":
    main()