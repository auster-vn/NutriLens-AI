from hashlib import sha256

from app.core.models import ProductLabelExtraction
from app.products.label_extraction import EXTRACTOR_VERSION, LabelImageError, OcrUnavailableError, extract_label
from fastapi import HTTPException


async def build_extraction(
    normalized_barcode: str, image_bytes: bytes, mime: str, owner: str, user_id: str | None, recognize=extract_label
) -> ProductLabelExtraction:
    try:
        ocr, parsed = await recognize(image_bytes)
    except LabelImageError as exc:
        if str(exc).startswith("Label image quality is too low"):
            raise HTTPException(
                status_code=422,
                detail={"code": "LABEL_IMAGE_QUALITY", "message": "Label image quality is too low."},
            ) from exc
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except OcrUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    extracted_json = {
        "_owner": owner,
        "ingredients_text": parsed.ingredients_text,
        "allergens": parsed.allergens,
        "traces": parsed.traces,
        "additives": parsed.additives,
        "nutriments": parsed.nutriments,
        "ingredient_entities": parsed.ingredient_entities,
        "fields": parsed.fields,
        "blocks": parsed.blocks,
    }
    extraction = ProductLabelExtraction(
        barcode=normalized_barcode,
        user_id=user_id,
        image_sha256=sha256(image_bytes).hexdigest(),
        image_mime=mime,
        ocr_provider=ocr.provider,
        extractor_version=EXTRACTOR_VERSION,
        raw_text=ocr.text,
        words_json=[word.as_dict() for word in ocr.words],
        preprocessing_json=ocr.preprocessing.as_dict() if ocr.preprocessing else {},
        provider_runs_json=ocr.provider_runs,
        extracted_json=extracted_json,
        confidence=parsed.confidence,
        validation_issues=parsed.validation_issues,
    )
    return extraction
