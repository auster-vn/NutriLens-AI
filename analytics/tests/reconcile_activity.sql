with totals as (
  select (select count(*) from {{ source('app', 'rag_answer_audit') }} where cast(created_at as date) < current_date) as source_answers,
         (select coalesce(sum(answer_count), 0) from {{ ref('fct_rag_daily') }} where activity_date < current_date) as mart_answers,
         (select count(*) from {{ source('app', 'data_pipeline_runs') }} where cast(started_at as date) < current_date) as source_runs,
         (select coalesce(sum(run_count), 0) from {{ ref('fct_pipeline_daily') }} where activity_date < current_date) as mart_runs
)
select * from totals where source_answers <> mart_answers or source_runs <> mart_runs
