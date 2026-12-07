select
  count(*) as product_count,
  count(case when completeness_score >= 80 then 1 end) as high_completeness_count,
  count(case when completeness_score is null then 1 end) as unknown_completeness_count,
  count(case when completeness_score < 0 or completeness_score > 100 then 1 end) as invalid_completeness_count
from {{ source('app', 'product_cache') }}
