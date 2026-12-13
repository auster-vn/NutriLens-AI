from app.products.openfoodfacts import normalize_open_food_facts
from app.products.service import utc_now_naive


def test_product_cache_timestamp_is_postgres_compatible():
    timestamp = utc_now_naive()

    assert timestamp.tzinfo is None


def test_normalize_open_food_facts_keeps_only_raw_summary():
    product = normalize_open_food_facts(
        "12345678",
        {
            "status": 1,
            "product": {
                "product_name": "Demo Bar",
                "brands": "Nutri Demo",
                "categories_tags": ["en:snacks"],
                "ingredients_text": "oats, milk",
                "allergens_tags": ["en:milk"],
                "additives_tags": ["en:e330"],
                "nutriments": {"sugars_100g": 12, "proteins_100g": 8},
                "nutriscore_grade": "c",
                "last_modified_t": 123,
                "very_large_field": "x" * 1000,
            },
        },
    )

    assert product["name"] == "Demo Bar"
    assert product["allergens"] == ["milk"]
    assert "raw_payload" not in product
    assert product["raw_summary"] == {"status": 1, "last_modified_t": 123, "rev": None}
    assert product["completeness_score"] > 0


def test_product_grade_statuses_do_not_reach_the_cache_as_grades():
    # Open Food Facts also sends status strings in its grade fields. On
    # PostgreSQL, "not-applicable" used to make the entire product insert fail.
    fields = {"nutriscore_grade": "e", "ecoscore_grade": "not-applicable", "nutriments": {"sugars_100g": 2}}
    product = normalize_open_food_facts("12345678", {"product": fields})
    assert product["ecoscore"] is None
    assert product["nutriscore"] == "e"
    assert product["nutriments"] == fields["nutriments"]

    for status in ("not-applicable", "unknown", "", None, ["a"], "unrecognized-grade"):
        result = normalize_open_food_facts("12345678", {"nutriscore_grade": status, "ecoscore_grade": status})
        assert result["nutriscore"] is None
        assert result["ecoscore"] is None
        assert result["completeness_score"] == 0


def test_product_grades_preserve_the_environmental_scale():
    for grade in ("a+", "a-plus", "a", "b", "c", "d", "e", "f"):
        product = normalize_open_food_facts("12345678", {"nutriscore_grade": " B ", "ecoscore_grade": grade})
        assert product["nutriscore"] == "b"
        assert product["ecoscore"] == grade


def test_compare_uses_selected_nutrient_and_only_matching_bases():
    from app.products.router import _compare_dimensions, _comparison_summary

    a = {"sugars_100ml": 3, "proteins_100ml": 0.2, "sodium_100g": 0.1}
    b = {"sugars_100ml": 6.5, "proteins_100ml": 0, "sodium_100ml": 0.2}
    rows = _compare_dimensions(a, b)
    assert "A ít hơn B 3,5 g đường" in _comparison_summary(rows, "low_sugar", "A", "B")
    assert "A nhiều hơn B 0,2 g đạm" in _comparison_summary(rows, "high_protein", "A", "B")
    assert "Chưa đủ số liệu natri" in _comparison_summary(rows, "low_sodium", "A", "B")
