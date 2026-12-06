"""Contracts pipeline: scanned PDF -> OCR -> spacing repair -> clause chunks -> embeddings -> ChromaDB."""
import json
import re

import chromadb
from chromadb.config import Settings

from app import config
from app.llm import embed
from app.rag.ocr import ocr_pdf
from app.rag.textfix import ai_spaces, rule_spaces

# Document register: what a document-management system would record at upload time.
DOC_TITLES = {
    "01_usd_term_loan": "USD Term Loan Agreement",
    "02_egp_revolving_facility": "EGP Revolving Credit Facility",
    "03_raw_material_supply": "Raw Material Supply Agreement",
    "04_distribution_agreement": "Distribution Agreement",
    "05_treasury_policy": "Board Treasury Policy",
}

CHUNKS_PATH = config.DATA_DIR / "ocr" / "chunks.json"
COLLECTION = "contracts"

SECTION_RE = re.compile(r"^(\d+)\.\s+(.+)$")              # "5. PRICE AND CURRENCY"
CLAUSE_RE = re.compile(r"^(\d+\.\d+)\s+(.*)$")            # "5.3 If the USD/EGP ..."
SUBCLAUSE_RE = re.compile(r"^\(([a-z])\)\s*(.*)$")         # "(a) The Borrower ..."


def chunk_document(stem: str, pages: list[dict]) -> list[dict]:
    """Group OCR lines into one chunk per clause / sub-clause, remembering the page it starts on."""
    title = DOC_TITLES.get(stem, stem)
    chunks, current = [], None
    section, clause = "", ""

    def start(clause_id: str, text: str, page: int):
        nonlocal current
        current = {"doc": title, "file": f"{stem}.pdf", "page": page, "section": section,
                   "clause": clause_id, "lines": [text]}
        chunks.append(current)

    for p in pages:
        for raw in p["lines"]:
            line = rule_spaces(raw.strip())
            if not line or "FORDEMONSTRATIONPURPOSES" in line.upper().replace(" ", ""):
                continue   # the banner line
            if m := CLAUSE_RE.match(line):
                clause = m.group(1)
                start(clause, line, p["page"])
            elif (m := SUBCLAUSE_RE.match(line)) and clause:
                start(f"{clause}({m.group(1)})", line, p["page"])
            elif (m := SECTION_RE.match(line)) and m.group(2).replace(" ", "").isupper():
                section, clause, current = line, "", None
            elif current is None:
                start("Preamble", line, p["page"])
            else:
                current["lines"].append(line)

    for c in chunks:
        c["ocr_lines"] = c.pop("lines")
        c["ocr_text"] = " ".join(c["ocr_lines"])
    return chunks


def build(use_ai_spacing: bool = True) -> list[dict]:
    all_chunks = []
    for pdf in sorted(config.CONTRACTS_PDF_DIR.glob("*.pdf")):
        pages = ocr_pdf(pdf)
        conf = sum(p["confidence"] for p in pages) / len(pages)
        chunks = chunk_document(pdf.stem, pages)
        fixed = 0
        for c in chunks:
            c["text"], ok = ai_spaces(c["ocr_text"], c["ocr_lines"]) if use_ai_spacing else (c["ocr_text"], False)
            if c["section"]:
                c["section"], _ = ai_spaces(c["section"]) if use_ai_spacing else (c["section"], False)
            fixed += ok
        print(f"  {pdf.name}: {len(pages)} page(s), OCR confidence {conf:.2f}, "
              f"{len(chunks)} clauses, AI spacing accepted {fixed}/{len(chunks)}")
        all_chunks.extend(chunks)

    for i, c in enumerate(all_chunks):
        c["id"] = f"{c['file']}#{c['clause']}#{i}"
    CHUNKS_PATH.parent.mkdir(parents=True, exist_ok=True)
    CHUNKS_PATH.write_text(json.dumps(all_chunks, indent=2, ensure_ascii=False), encoding="utf-8")
    return all_chunks


def store(chunks: list[dict]) -> None:
    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR), settings=Settings(anonymized_telemetry=False))
    try:
        client.delete_collection(COLLECTION)
    except Exception:
        pass
    col = client.create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})
    docs = [f"{c['doc']} | {c['section']} | Clause {c['clause']}: {c['text']}" for c in chunks]
    col.add(
        ids=[c["id"] for c in chunks],
        documents=[c["text"] for c in chunks],
        embeddings=embed([f"search_document: {d}" for d in docs]),
        metadatas=[{k: c[k] for k in ("doc", "file", "page", "section", "clause")} for c in chunks],
    )
    print(f"  stored {len(chunks)} clauses in ChromaDB")
