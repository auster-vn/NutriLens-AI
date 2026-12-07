select
  cast(created_at as date) as activity_date,
  count(*) as valid_scans,
  count(case when outcome = 'useful' then 1 end) as useful_scans,
  count(case when outcome = 'not_found' then 1 end) as not_found,
  avg(case when outcome = 'useful' then 1.0 else 0.0 end) as useful_rate
from {{ source('app', 'scan_outcomes') }}
group by 1
