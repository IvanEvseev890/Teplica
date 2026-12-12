# Разрешённые маршруты secure

Извлечены из кода сборки. Всего 41 точных троек, запрет по умолчанию.

| Отправитель | Получатель | Операция |
|---|---|---|
| ui | simulator | snapshot_request |
| simulator | ui | state_snapshot |
| security_monitor | ui | diagnostic |
| ui | scenario_runner | scenario_start |
| ui | scenario_runner | scenario_step |
| ui | scenario_runner | scenario_manual_water |
| ui | scenario_runner | workspace_start |
| scenario_runner | simulator | world_load |
| scenario_runner | simulator | world_step |
| simulator | scenario_runner | world_done |
| scenario_runner | ui | scenario_status |
| scenario_runner | ui | trial_result |
| simulator | ui | action_observed |
| simulator | scenario_runner | action_observed |
| simulator | scenario_runner | state_snapshot |
| ui | profiles | profile_list |
| ui | profiles | profile_add |
| ui | profiles | profile_remove |
| ui | profiles | cycle_start |
| ui | profiles | irrigation_request |
| ui | profiles | profile_update |
| ui | profiles | tank_refill |
| ui | profiles | game_action |
| profiles | ui | product_reply |
| profiles | controller | care_request |
| controller | ui | product_reply |
| controller | simulator | care_begin |
| simulator | controller | care_result |
| simulator | planner | care_sample |
| planner | water_guard | water_check |
| water_guard | planner | water_checked |
| planner | climate | climate_check |
| climate | planner | climate_checked |
| planner | simulator | care_plan |
| controller | archive | archive_put |
| archive | controller | archive_stored |
| ui | archive | archive_list |
| archive | ui | archive_reply |
| ui | archive | archive_delete |
| controller | simulator | care_refill |
| controller | simulator | care_manual |
