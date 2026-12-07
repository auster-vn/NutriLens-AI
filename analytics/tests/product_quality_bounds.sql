select * from {{ ref('product_quality') }} where invalid_completeness_count > 0
