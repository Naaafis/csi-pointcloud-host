"""Index csi-rag-docs/ into ChromaDB for the RAG proxy."""
import sys
from pathlib import Path

import chromadb

DOCS_DIR = Path.home() / "wifi-sensing-demo" / "csi-rag-docs"
CHROMA_PATH = Path(__file__).resolve().parent / "chroma_db"
COLLECTION_NAME = "csi_docs"

TEXT_EXTS = {
    ".py", ".md", ".txt", ".yml", ".yaml", ".toml",
    ".sh", ".rst", ".cfg", ".ini", ".json", ".rs",
}
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "target"}

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 100


def chunk_text(text: str, size: int, overlap: int):
    if len(text) <= size:
        return [text]
    chunks = []
    start = 0
    while start < len(text):
        chunks.append(text[start:start + size])
        start += size - overlap
    return chunks


def main():
    client = chromadb.PersistentClient(path=str(CHROMA_PATH))
    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass
    collection = client.create_collection(COLLECTION_NAME)

    docs, metas, ids = [], [], []

    for path in DOCS_DIR.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix.lower() not in TEXT_EXTS:
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if not text.strip():
            continue

        rel = path.relative_to(DOCS_DIR)
        for i, chunk in enumerate(chunk_text(text, CHUNK_SIZE, CHUNK_OVERLAP)):
            docs.append(chunk)
            metas.append({"source": str(rel), "chunk": i})
            ids.append(f"{rel}::{i}")

    if not docs:
        print(f"No documents found under {DOCS_DIR}")
        sys.exit(1)

    BATCH = 100
    for i in range(0, len(docs), BATCH):
        collection.add(
            documents=docs[i:i + BATCH],
            metadatas=metas[i:i + BATCH],
            ids=ids[i:i + BATCH],
        )
        print(f"  indexed {min(i + BATCH, len(docs))}/{len(docs)} chunks")

    print(f"\nDone. {len(docs)} chunks from {DOCS_DIR}\n")

    test_query = "input tensor shape csi2pointcloud"
    results = collection.query(query_texts=[test_query], n_results=3)
    print(f"Smoke test — query: {test_query!r}")
    for i, (doc, meta) in enumerate(zip(results["documents"][0], results["metadatas"][0])):
        snippet = " ".join(doc.split())[:120]
        print(f"  [{i}] {meta['source']}: {snippet}...")


if __name__ == "__main__":
    main()
