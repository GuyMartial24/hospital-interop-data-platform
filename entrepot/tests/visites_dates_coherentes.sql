-- Aucune visite ne se termine avant d'avoir commencé.
select visit_occurrence_id, visit_start_datetime, visit_end_datetime
from {{ ref('visit_occurrence') }}
where visit_end_datetime < visit_start_datetime
