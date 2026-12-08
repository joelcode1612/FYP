select 'X1_COLS ' || string_agg(column_name, ',' order by ordinal_position) from information_schema.columns where table_schema='public' and table_name='ml_explanation_cache';
select 'X2_COLS_READBACK ' || string_agg(column_name, ',' order by ordinal_position) from information_schema.columns where table_schema='public' and table_name='ee01_report_readbacks';
select 'X3_EXPLANATION_ROWS ' || format('total=%s', (select count(*) from public.ml_explanation_cache));
select 'X4_READBACK_ROWS ' || format('total=%s', (select count(*) from public.ee01_report_readbacks));
select 'X5_CATEGORY_CELLS ' || format('total=%s', (select count(*) from public.ee01_category_cells));
select 'X6_SNAPSHOT_STATUS ' || string_agg(status || '=' || n::text, ', ' order by status) from (select status, count(*) n from public.ee01_measurement_snapshots group by status) x;
select 'X7_RELEASE_CLASS ' || string_agg(source_class || '=' || n::text, ', ' order by source_class) from (select source_class, count(*) n from public.cq_manifest_releases group by source_class) y;
select 'X8_COLLECTION_STATE ' || string_agg(column_name, ',' order by ordinal_position) from information_schema.columns where table_schema='public' and table_name='cq_collection_state';
