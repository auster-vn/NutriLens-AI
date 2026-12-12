from datetime import UTC, datetime
from hashlib import sha256
from math import isfinite
from uuid import NAMESPACE_URL, uuid5

from app.auth.security import get_optional_user
from app.core.database import get_session
from app.core.models import (
    LabelJob,
    LabelProposal,
    ProductCache,
    ProductLabelExtraction,
    ScanOutcome,
    User,
    UserProfile,
)
from app.core.security import validate_barcode
from app.products.catalog import catalog_lock, label_owner, resolve_product, snapshot, version_id
from app.products.label_extraction import extract_label
from app.products.label_store import build_extraction
from app.products.openfoodfacts import _completeness_score
from app.products.scoring import _num, score_product
from app.products.service import product_to_schema, score_cached_product
from app.schemas.products import (
    LabelExtractionConfirmRequest,
    LabelExtractionOut,
    ProductCompareOut,
    ProductCompareRequest,
    ProductOut,
    ProductScanRequest,
    ProductScoreOut,
    ProductScoreRequest,
    ProductWithScore,
    UserProfileInput,
)
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

router = APIRouter(prefix="/api/products", tags=["products"])
MAX_LABEL_IMAGE_BYTES = 8 * 1024 * 1024
ALLOWED_LABEL_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}


def extraction_to_schema(extraction: ProductLabelExtraction) -> LabelExtractionOut:
    data = extraction.extracted_json or {}
    return LabelExtractionOut(
        id=extraction.id,
        barcode=extraction.barcode,
        status=extraction.status,
        image_sha256=extraction.image_sha256,
        raw_text=extraction.raw_text,
        ingredients_text=data.get("ingredients_text"),
        allergens=data.get("allergens") or [],
        traces=data.get("traces") or [],
        additives=data.get("additives") or [],
        nutriments=data.get("nutriments") or {},
        confidence=extraction.confidence,
        validation_issues=extraction.validation_issues or [],
        ocr_provider=extraction.ocr_provider,
        extractor_version=extraction.extractor_version,
        words=extraction.words_json or [],
        preprocessing=extraction.preprocessing_json or {},
        provider_runs=extraction.provider_runs_json or [],
        blocks=data.get("blocks") or [],
        fields=data.get("fields") or {},
        ingredient_entities=data.get("ingredient_entities") or [],
    )


@router.post("/scan", response_model=ProductWithScore)
async def scan_product(
    request: ProductScanRequest,
    owner: str = Depends(label_owner),
    user: User | None = Depends(get_optional_user),
    session: AsyncSession = Depends(get_session),
) -> ProductWithScore:
    barcode = validate_barcode(request.barcode, request.barcode_format)
    try:
        result = await _product_with_score(session, barcode, owner, user, request.user_profile, record=True)
    except HTTPException as exc:
        session.add(ScanOutcome(outcome="not_found" if exc.status_code == 404 else "error"))
        await session.commit()
        raise
    product = result.product
    useful = any(
        key.endswith(("_100g", "_100ml"))
        and (number := _num(product.nutriments, key)) is not None
        and isfinite(number)
        and number >= 0
        for key in product.nutriments
    ) or any(
        field.get("basis") in {"serving", "100g", "100ml"}
        and field.get("raw_value")
        and str(field["raw_value"]).lower().endswith((" g", " mg", " kcal", " kj"))
        for field in product.label_fields.values()
    )
    session.add(ScanOutcome(outcome="useful" if useful and product.source else "insufficient"))
    await session.commit()
    return result


@router.get("/{barcode}/summary", response_model=ProductWithScore)
async def product_summary(
    barcode: str,
    version: str | None = None,
    owner: str = Depends(label_owner),
    user: User | None = Depends(get_optional_user),
    session: AsyncSession = Depends(get_session),
) -> ProductWithScore:
    return await _product_with_score(session, validate_barcode(barcode), owner, user, None, version=version)


async def _product_with_score(
    session: AsyncSession,
    barcode: str,
    owner: str,
    user: User | None,
    profile: UserProfileInput | None,
    *,
    version: str | None = None,
    record: bool = False,
) -> ProductWithScore:
    if profile is None and user is not None:
        stored_profile = await session.get(UserProfile, user.id)
        if stored_profile is not None:
            profile = UserProfileInput(
                age_group=stored_profile.age_group,
                goal=stored_profile.goal,
                allergies=stored_profile.allergies or [],
                diet=stored_profile.diet,
                disliked_ingredients=stored_profile.disliked_ingredients or [],
                budget_daily=stored_profile.budget_daily,
                biological_sex=stored_profile.biological_sex,
                age=stored_profile.age,
                height_cm=stored_profile.height_cm,
                weight_kg=stored_profile.weight_kg,
                activity_level=stored_profile.activity_level,
                target_weight_loss_kg_week=stored_profile.target_weight_loss_kg_week,
            )
    profile = profile or UserProfileInput()
    product = await resolve_product(session, barcode, owner, version)
    score = await score_cached_product(
        session,
        product,
        profile,
        record_scan=record and user is not None and product.source != "package_ocr_private",
        user_id=user.id if user else None,
    )
    return ProductWithScore(product=product_to_schema(product), score=score)


async def read_label_upload(barcode: str, image: UploadFile) -> tuple[str, bytes]:
    normalized_barcode = validate_barcode(barcode)
    if image.content_type not in ALLOWED_LABEL_IMAGE_TYPES:
        raise HTTPException(status_code=415, detail="Label image must be JPEG, PNG, or WebP.")
    image_bytes = await image.read(MAX_LABEL_IMAGE_BYTES + 1)
    if len(image_bytes) > MAX_LABEL_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Label image must not exceed 8 MB.")
    return normalized_barcode, image_bytes


@router.post("/label-jobs", status_code=202)
async def queue_label_job(
    barcode: str = Form(...),
    image: UploadFile = File(...),
    owner: str = Depends(label_owner),
    user: User | None = Depends(get_optional_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    code, data = await read_label_upload(barcode, image)
    job_id = str(uuid5(NAMESPACE_URL, f"nutrilens:ocr:{owner}:{code}:{sha256(data).hexdigest()}"))
    insert = pg_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert
    await session.execute(
        insert(LabelJob)
        .values(
            id=job_id, owner=owner, user_id=user.id if user else None, barcode=code, mime=image.content_type, image=data
        )
        .on_conflict_do_nothing(index_elements=["id"])
    )
    await session.commit()
    status = await session.scalar(select(LabelJob.status).where(LabelJob.id == job_id))
    return {"id": job_id, "status": status}


@router.get("/label-jobs/{job_id}")
async def label_job_status(
    job_id: str, owner: str = Depends(label_owner), session: AsyncSession = Depends(get_session)
) -> dict:
    job = await session.scalar(
        select(LabelJob).options(defer(LabelJob.image)).where(LabelJob.id == job_id, LabelJob.owner == owner)
    )
    if not job:
        raise HTTPException(404, "Không tìm thấy lượt đọc nhãn.")
    result = await session.get(ProductLabelExtraction, job.result_id) if job.result_id else None
    return {
        "id": job.id,
        "status": job.status,
        "attempts": job.attempts,
        "error": job.error,
        "result": extraction_to_schema(result) if result else None,
    }


@router.post("/label-extractions", response_model=LabelExtractionOut, status_code=201)
async def create_label_extraction(
    barcode: str = Form(...),
    image: UploadFile = File(...),
    owner: str = Depends(label_owner),
    user: User | None = Depends(get_optional_user),
    session: AsyncSession = Depends(get_session),
) -> LabelExtractionOut:
    code, data = await read_label_upload(barcode, image)
    extraction = await build_extraction(code, data, image.content_type, owner, user.id if user else None, extract_label)
    session.add(extraction)
    await session.commit()
    await session.refresh(extraction)
    return extraction_to_schema(extraction)


@router.post("/label-extractions/{extraction_id}/confirm", response_model=ProductOut)
async def confirm_label_extraction(
    extraction_id: str,
    request: LabelExtractionConfirmRequest,
    owner: str = Depends(label_owner),
    user: User | None = Depends(get_optional_user),
    session: AsyncSession = Depends(get_session),
) -> ProductOut:
    extraction = await session.get(ProductLabelExtraction, extraction_id)
    if extraction is None:
        raise HTTPException(status_code=404, detail="Label extraction not found.")
    if extraction.user_id is not None and (user is None or extraction.user_id != user.id):
        raise HTTPException(status_code=403, detail="You cannot confirm another user's extraction.")
    recorded_owner = (extraction.extracted_json or {}).get("_owner")
    if recorded_owner != owner and not (not recorded_owner and user and extraction.user_id == user.id):
        raise HTTPException(403, "Nhãn này thuộc một phiên khác.")
    await catalog_lock(session, extraction.barcode)
    previous = await session.get(LabelProposal, extraction_id)
    if previous:
        # A concurrent confirmation can commit while this request waits for the catalog lock.
        await session.refresh(extraction)
        stored = extraction.extracted_json or {}
        prior_request = stored.get("confirmation_request") or stored.get("confirmed") or {}
        prior = {"reviewed_fields": [], "consent_evaluation": False, "traces": None, **prior_request}
        if prior != request.model_dump():
            raise HTTPException(409, "Đề nghị đã được ghi nhận với dữ liệu khác.")
        return product_to_schema(ProductCache(**previous.payload, cached_at=previous.created_at))
    traces = request.traces if request.traces is not None else (extraction.extracted_json or {}).get("traces", [])
    fields = {}
    for key, observation in (extraction.extracted_json or {}).get("fields", {}).items():
        if observation.get("requires_review"):
            if key not in request.reviewed_fields:
                continue
            expected = observation.get("suggested_value")
            if expected != request.nutriments.get(key):
                continue  # A manual correction supersedes the original OCR row.
            observation = {**observation, "value": expected, "requires_review": False}
        if not key.endswith(("_100g", "_100ml")) or observation.get("value") == request.nutriments.get(key):
            fields[key] = observation
    if request.traces is None and extraction.ocr_provider == "rapidocr-latin":
        traces = []
    product_data = {
        "barcode": extraction.barcode,
        "name": request.name.strip(),
        "brand": request.brand.strip() if request.brand else None,
        "categories": [],
        "ingredients_text": request.ingredients_text,
        "allergens": request.allergens,
        "additives": request.additives,
        "nutriments": request.nutriments,
        "nutriscore": None,
        "ecoscore": None,
        "image_url": None,
        "source": "package_ocr_private",
        "raw_summary": {
            "traces": traces,
            "fields": fields,
            "extraction_id": extraction.id,
            "image_sha256": extraction.image_sha256,
            "ocr_provider": extraction.ocr_provider,
            "extractor_version": extraction.extractor_version,
            "confidence": extraction.confidence,
        },
    }
    product_data["completeness_score"] = _completeness_score(product_data)
    current = await session.get(ProductCache, extraction.barcode)
    session.add(
        LabelProposal(
            id=extraction_id,
            barcode=extraction.barcode,
            owner_key=owner,
            base_version=version_id(snapshot(current)) if current else None,
            payload=product_data,
        )
    )
    product = ProductCache(**product_data, cached_at=datetime.now(UTC).replace(tzinfo=None))
    extraction_data = dict(extraction.extracted_json or {})
    extraction_data["confirmation_request"] = request.model_dump()
    extraction_data["confirmed"] = {
        "name": request.name.strip(),
        "brand": request.brand.strip() if request.brand else None,
        "ingredients_text": request.ingredients_text,
        "allergens": request.allergens,
        "traces": traces,
        "additives": request.additives,
        "nutriments": request.nutriments,
    }
    extraction.extracted_json = extraction_data
    extraction.status = "pending_review"
    extraction.confirmed_at = datetime.now(UTC).replace(tzinfo=None)
    await session.commit()
    return product_to_schema(product)


@router.get("/{barcode}", response_model=ProductOut)
async def get_product(
    barcode: str,
    version: str | None = None,
    owner: str = Depends(label_owner),
    session: AsyncSession = Depends(get_session),
) -> ProductOut:
    product = await resolve_product(session, validate_barcode(barcode), owner, version)
    return product_to_schema(product)


@router.post("/score", response_model=ProductScoreOut)
async def score_product_payload(request: ProductScoreRequest) -> ProductScoreOut:
    return score_product(
        request.nutriments,
        request.allergens,
        request.additives,
        request.nutriscore,
        request.user_profile,
        request.ingredients_text,
        request.traces,
    )


@router.post("/compare", response_model=ProductCompareOut)
async def compare_products(
    request: ProductCompareRequest,
    owner: str = Depends(label_owner),
    session: AsyncSession = Depends(get_session),
) -> ProductCompareOut:
    product_a = await resolve_product(session, validate_barcode(request.barcode_a), owner, request.version_a)
    product_b = await resolve_product(session, validate_barcode(request.barcode_b), owner, request.version_b)
    score_a = await score_cached_product(session, product_a, request.user_profile)
    score_b = await score_cached_product(session, product_b, request.user_profile)

    dims = _compare_dimensions(product_a.nutriments or {}, product_b.nutriments or {})
    recommendation = _comparison_summary(
        dims, request.user_profile.goal, product_a.name or product_a.barcode, product_b.name or product_b.barcode,
    )

    return ProductCompareOut(
        product_a=ProductWithScore(product=product_to_schema(product_a), score=score_a),
        product_b=ProductWithScore(product=product_to_schema(product_b), score=score_b),
        recommendation=recommendation,
        dimensions=dims,
    )


def _comparison_summary(rows: list[dict], goal: str, first: str, second: str) -> str:
    target = {
        "low_sugar": ("sugars", "đường"), "low_sodium": ("sodium", "natri"),
        "high_protein": ("proteins", "đạm"), "weight_loss": ("energy-kcal", "năng lượng"),
    }.get(goal)
    pairs = [r for r in rows if r["a"] is not None and r["b"] is not None]
    if not target:
        if not pairs:
            return "Chưa có chỉ số nào được ghi trên cùng 100 g hoặc cùng 100 ml ở cả hai nhãn."
        return "Hãy đối chiếu các dòng có đủ hai giá trị rồi kiểm tra lượng bạn thực sự ăn."
    nutrient, label = target
    if first == second:
        first, second = f"{first} (A)", f"{second} (B)"
    summaries = []
    for row in pairs:
        if not row["key"].startswith(nutrient + "_"):
            continue
        basis = "100 ml" if row["key"].endswith("_100ml") else "100 g"
        a, b = row["a"], row["b"]
        if a == b:
            summaries.append(f"Hai nhãn ghi cùng lượng {label} trên {basis}.")
            continue
        higher = goal == "high_protein"
        left, right = (first, second) if (a > b) == higher else (second, first)
        amount = format(abs(a - b), ".6g").replace(".", ",")
        unit = "kcal" if nutrient == "energy-kcal" else f"g {label}"
        direction = "nhiều" if higher else "ít"
        summaries.append(f"Trên {basis}, {left} {direction} hơn {right} {amount} {unit}.")
    return " ".join(summaries) or f"Chưa đủ số liệu {label} trên cùng 100 g hoặc cùng 100 ml để so sánh."


def _compare_dimensions(a: dict, b: dict) -> list[dict]:
    labels = {
        "sugars_100g": "Đường",
        "energy-kcal_100g": "Năng lượng",
        "proteins_100g": "Đạm",
        "sodium_100g": "Natri",
        "saturated-fat_100g": "Chất béo bão hòa",
        "fiber_100g": "Chất xơ",
    }
    bases = [
        suffix for suffix in ("100g", "100ml") if any(key.endswith("_" + suffix) for key in a.keys() | b.keys())
    ] or ["100g"]
    rows = []
    for basis in bases:
        denominator = "100 g" if basis == "100g" else "100 ml"
        for mass_key, label in labels.items():
            key = mass_key.replace("100g", basis)
            unit = "kcal" if key.startswith("energy-kcal") else "g"
            rows.append({"key": key, "label": f"{label} ({unit}/{denominator})", "a": _num(a, key), "b": _num(b, key)})
    return rows
