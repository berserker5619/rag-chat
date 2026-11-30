"""
Build ChromaDB vector index with continuity metadata & real-time progress view.

Usage:
  python build_index.py --universe starwars
  python build_index.py --universe marvel --port 8090
  python build_index.py --universe dc     --no-web
"""

import json
import argparse
from typing import Any
import ollama
import chromadb

from config import SUPPORTED_UNIVERSES, EMBEDDING_MODEL
from continuity import infer_continuity_from_title
from progress_ui import ProgressTracker


def build(universe: str, batch_size: int = 32, web: bool = True, port: int = 8090) -> None:
    cfg = SUPPORTED_UNIVERSES[universe]
    data_file = cfg["data_file"]
    chroma_dir = cfg["chroma_dir"]
    col_name = cfg["collection"]

    with open(data_file, "r", encoding="utf-8") as f:
        chunks = json.load(f)

    client = chromadb.PersistentClient(path=chroma_dir)
    col = client.get_or_create_collection(name=col_name)

    tracker = ProgressTracker("index", universe, total=len(chunks), web=web, port=port)
    try:
        for i in range(0, len(chunks), batch_size):
            batch = chunks[i : i + batch_size]
            ids: list[str]   = []
            docs: list[str]  = []
            metas: list[Any] = []
            embs: list[Any]  = []

            for c in batch:
                src  = c.get("source", "Unknown")
                cont = c.get("continuity") or infer_continuity_from_title(src, universe)
                try:
                    emb = ollama.embeddings(model=EMBEDDING_MODEL, prompt=c["text"])["embedding"]
                except Exception as e:
                    tracker.update(
                        completed_delta=1,
                        current=src,
                        log_tag="error",
                        log_msg=f"Embed failed ({c['id']}): {e}",
                        error=True,
                    )
                    continue
                ids.append(str(c["id"]))
                docs.append(c["text"])
                metas.append({
                    "source"    : src,
                    "universe"  : universe,
                    "continuity": cont,
                })
                embs.append(emb)
                tracker.update(
                    completed_delta=1,
                    chunks_delta=1,
                    continuity=cont,
                    current=src,
                )

            if ids:
                col.upsert(ids=ids, documents=docs, metadatas=metas, embeddings=embs)

        tracker.finish(f"Indexed {col.count()} chunks into {col_name}")
    finally:
        tracker.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build Omniverse ChromaDB index")
    parser.add_argument("--universe", required=True, choices=list(SUPPORTED_UNIVERSES.keys()))
    parser.add_argument("--port", type=int, default=8090, help="Live web dashboard port")
    parser.add_argument("--no-web", action="store_true", help="Disable browser progress dashboard")
    args = parser.parse_args()
    build(args.universe, web=not args.no_web, port=args.port)
