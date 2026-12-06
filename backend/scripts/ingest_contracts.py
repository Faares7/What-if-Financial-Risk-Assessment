"""Read the scanned contracts with OCR and load them into the search library.

Run from backend/:  .venv\\Scripts\\python.exe -m scripts.ingest_contracts
"""
import time

from app.rag.ingest import build, store


def main():
    t = time.time()
    print("OCR + clause splitting + spacing repair:")
    chunks = build()
    print("Embedding:")
    store(chunks)
    print(f"Done in {time.time() - t:.0f}s. Clauses saved to data/ocr/chunks.json")


if __name__ == "__main__":
    main()
