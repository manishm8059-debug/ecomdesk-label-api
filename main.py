import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import List, Literal

import fitz
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

app = FastAPI(title="EcomDesk Label API", version="1.0.0")

allowed_origins = [x.strip() for x in os.getenv("ALLOWED_ORIGINS", "*").split(",") if x.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins or ["*"],
    allow_credentials=False,
    allow_methods=["POST", "GET", "OPTIONS"],
    allow_headers=["*"],
)

COURIERS = [
    ("Delhivery", re.compile(r"\bdelhivery\b", re.I)),
    ("Ecom Express", re.compile(r"\becom\s*(express|xpress)\b", re.I)),
    ("Xpressbees", re.compile(r"\bxpress\s*bees?\b|\bxpressbees\b", re.I)),
    ("Shadowfax", re.compile(r"\bshadowfax\b", re.I)),
    ("DTDC", re.compile(r"\bdtdc\b", re.I)),
    ("Blue Dart", re.compile(r"\bblue\s*dart\b", re.I)),
    ("India Post", re.compile(r"\b(india|speed)\s*post\b", re.I)),
    ("Ekart", re.compile(r"\bekart\b", re.I)),
    ("Valmo", re.compile(r"\bvalmo\b", re.I)),
]

TABLE_RE = re.compile(
    r"Product\s+Details\s+SKU\s+Size\s+Qty\s+Color\s+Order\s+No\.?\s*"
    r"([A-Za-z0-9][A-Za-z0-9._/-]*)\s+"
    r"(?:Free\s+Size|XXXL|XXL|XL|XS|S|M|L|\d{1,3})\s+(\d{1,3})\b",
    re.I,
)
SKU_FALLBACK_RE = re.compile(r"\bSKU\s*[:#-]?\s*([A-Za-z0-9][A-Za-z0-9._/-]{1,79})", re.I)
QTY_FALLBACK_RE = re.compile(r"\b(?:Qty|Quantity)\s*[:#-]?\s*(\d{1,3})\b", re.I)


def norm(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip().casefold()


def parse_page(page: fitz.Page, index: int) -> dict:
    text = re.sub(r"\s+", " ", page.get_text("text") or " ").strip()
    courier = ""
    for name, pattern in COURIERS:
        if pattern.search(text):
            courier = name
            break

    table = TABLE_RE.search(text)
    sku = table.group(1) if table else ""
    qty = int(table.group(2)) if table else 1
    if not sku:
        fallback = SKU_FALLBACK_RE.search(text)
        sku = fallback.group(1) if fallback else ""
    if not table:
        qty_match = QTY_FALLBACK_RE.search(text)
        qty = int(qty_match.group(1)) if qty_match else 1

    return {"index": index, "courier": courier, "sku": sku, "qty": max(qty, 1)}


def sort_key(entry: dict, keys: List[str]):
    values = []
    for key in keys:
        if key == "quantity":
            values.append(entry["qty"])
        elif key == "courier":
            values.append(norm(entry["courier"]))
        elif key == "sku":
            values.append(norm(entry["sku"]))
    values.append(entry["index"])
    return tuple(values)


def crop_page(page: fitz.Page):
    rect = page.rect
    # Preserve the upper 62% label region, matching the existing EcomDesk crop mode.
    page.set_cropbox(fitz.Rect(rect.x0, rect.y0, rect.x1, rect.y0 + rect.height * 0.62))


@app.get("/")
def root():
    return {"service": "EcomDesk bulk label API", "status": "ok"}


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/api/process-meesho")
async def process_meesho(
    file: UploadFile = File(...),
    sort_keys: str = Form("courier,sku,quantity"),
    mode: Literal["sort", "crop"] = Form("sort"),
):
    if file.content_type not in {"application/pdf", "application/x-pdf"} and not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Please upload a PDF file.")

    keys = [k.strip().lower() for k in sort_keys.split(",") if k.strip() in {"courier", "sku", "quantity"}]
    if mode == "sort" and not keys:
        raise HTTPException(status_code=400, detail="Choose at least one sort field.")

    temp_dir = Path(tempfile.mkdtemp(prefix="ecomdesk_"))
    source_path = temp_dir / "input.pdf"
    output_path = temp_dir / "meesho-processed-labels.pdf"

    try:
        with source_path.open("wb") as target:
            while chunk := await file.read(1024 * 1024):
                target.write(chunk)

        source = fitz.open(source_path)
        if source.page_count == 0:
            source.close()
            raise HTTPException(status_code=400, detail="The PDF has no pages.")
        if source.page_count > 2500:
            source.close()
            raise HTTPException(status_code=400, detail="Maximum 2500 labels per file for this test API.")

        pages = [parse_page(source[i], i) for i in range(source.page_count)]
        order = sorted(pages, key=lambda item: sort_key(item, keys)) if mode == "sort" else pages

        output = fitz.open()
        for item in order:
            output.insert_pdf(source, from_page=item["index"], to_page=item["index"])

        if mode == "crop":
            for page in output:
                crop_page(page)

        output.save(output_path, garbage=4, deflate=True)
        output.close()
        source.close()

        headers = {
            "X-EcomDesk-Pages": str(len(pages)),
            "X-EcomDesk-Detected-Courier": str(sum(bool(p["courier"]) for p in pages)),
            "X-EcomDesk-Detected-SKU": str(sum(bool(p["sku"]) for p in pages)),
        }
        return FileResponse(output_path, media_type="application/pdf", filename="meesho-processed-labels.pdf", headers=headers, background=None)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"PDF could not be processed: {str(exc)}")
    finally:
        # Render test service is ephemeral. Files are cleaned when the request finishes;
        # output remains available until FileResponse completes streaming.
        pass
