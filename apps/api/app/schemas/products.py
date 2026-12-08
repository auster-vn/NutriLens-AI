from typing import Annotated

from pydantic import BaseModel, Field


class UserProfileInput(BaseModel):
    age_group: str | None = None
    goal: str = "general"
    allergies: list[str] = Field(default_factory=list)
    diet: str | None = None
    disliked_ingredients: list[str] = Field(default_factory=list)
    budget_daily: float | None = None
    biological_sex: str | None = Field(default=None, pattern="^(male|female)$")
    age: int | None = Field(default=None, ge=18, le=100)
    height_cm: float | None = Field(default=None, ge=120, le=230)
    weight_kg: float | None = Field(default=None, ge=30, le=350)
    activity_level: str | None = Field(
        default=None,
        pattern="^(sedentary|light|moderate|very_active|extra_active)$",
    )
    target_weight_loss_kg_week: float | None = Field(default=None, ge=0, le=1.5)


class TdeeResult(BaseModel):
    bmr_kcal: int
    tdee_kcal: int
    requested_deficit_kcal: int
    recommended_deficit_kcal: int
    target_calories_kcal: int
    maintenance_range_kcal: tuple[int, int]
    recommended_loss_kg_week: float
    activity_factor: float
    warnings: list[str] = Field(default_factory=list)


class ProductOut(BaseModel):
    version_id: str | None = None
    verified_at: str | None = None
    stale: bool = False
    label_fields: dict = Field(default_factory=dict)
    barcode: str
    name: str | None = None
    brand: str | None = None
    categories: list[str] = Field(default_factory=list)
    ingredients_text: str | None = None
    allergens: list[str] = Field(default_factory=list)
    traces: list[str] = Field(default_factory=list)
    additives: list[str] = Field(default_factory=list)
    nutriments: dict = Field(default_factory=dict)
    nutriscore: str | None = None
    ecoscore: str | None = None
    image_url: str | None = None
    source: str = "open_food_facts"
    completeness_score: float | None = None


class ProductScanRequest(BaseModel):
    barcode: str
    barcode_format: str | None = Field(default=None, max_length=32)
    user_profile: UserProfileInput | None = None


class ProductScoreRequest(BaseModel):
    nutriments: dict = Field(default_factory=dict)
    allergens: list[str] = Field(default_factory=list)
    traces: list[str] = Field(default_factory=list)
    additives: list[str] = Field(default_factory=list)
    nutriscore: str | None = None
    ingredients_text: str | None = None
    user_profile: UserProfileInput = Field(default_factory=UserProfileInput)


class ProductScoreOut(BaseModel):
    score: int
    label: str
    risk_level: str
    warnings: list[str]
    good_points: list[str]
    missing_data: list[str]
    disclaimer: str


class ProductWithScore(BaseModel):
    product: ProductOut
    score: ProductScoreOut


class LabelExtractionOut(BaseModel):
    image_sha256: str | None = None
    id: str
    barcode: str
    status: str
    raw_text: str
    ingredients_text: str | None = None
    allergens: list[str] = Field(default_factory=list)
    traces: list[str] = Field(default_factory=list)
    additives: list[str] = Field(default_factory=list)
    nutriments: dict = Field(default_factory=dict)
    confidence: float
    validation_issues: list[str] = Field(default_factory=list)
    ocr_provider: str
    extractor_version: str
    words: list[dict] = Field(default_factory=list)
    preprocessing: dict = Field(default_factory=dict)
    provider_runs: list[dict] = Field(default_factory=list)
    blocks: list[dict] = Field(default_factory=list)
    fields: dict = Field(default_factory=dict)
    ingredient_entities: list[dict] = Field(default_factory=list)


NUTRIENT_KEY = r"^(energy-kcal|proteins|carbohydrates|sugars|fat|saturated-fat|fiber|sodium|salt)_100(g|ml)$"


class LabelExtractionConfirmRequest(BaseModel):
    reviewed_fields: list[Annotated[str, Field(pattern=NUTRIENT_KEY)]] = Field(default_factory=list, max_length=18)
    consent_evaluation: bool = False
    name: str = Field(min_length=1, max_length=255)
    brand: str | None = Field(default=None, max_length=255)
    ingredients_text: str | None = Field(default=None, max_length=10000)
    allergens: list[str] = Field(default_factory=list)
    traces: list[str] | None = None
    additives: list[str] = Field(default_factory=list)
    nutriments: dict[
        Annotated[str, Field(pattern=NUTRIENT_KEY)],
        Annotated[float, Field(ge=0, allow_inf_nan=False)],
    ] = Field(default_factory=dict)


class ProductCompareRequest(BaseModel):
    barcode_a: str
    barcode_b: str
    version_a: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    version_b: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    user_profile: UserProfileInput = Field(default_factory=UserProfileInput)


class ProductCompareOut(BaseModel):
    product_a: ProductWithScore
    product_b: ProductWithScore
    recommendation: str
    dimensions: list[dict]


class LabelReview(BaseModel):
    approve: bool
    current_version: str | None = Field(max_length=64)
    reason: str = Field(min_length=1, max_length=500)
