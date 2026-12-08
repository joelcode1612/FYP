\pset format unaligned
select 'COUNTS ' || format('campaigns=%s participants=%s sessions=%s answer_rev=%s eff=%s receipts=%s snap=%s units=%s releases=%s',
  (select count(*) from public.cq_campaigns),
  (select count(*) from public.cq_participants),
  (select count(*) from public.cq_sessions),
  (select count(*) from public.cq_answer_revisions),
  (select count(*) from public.cq_effective_answers),
  (select count(*) from public.cq_submission_receipts),
  (select count(*) from public.ee01_measurement_snapshots),
  (select count(*) from public.ee01_source_units),
  (select count(*) from public.cq_manifest_releases));
select 'COLS_SNAP ' || string_agg(column_name, ',' order by ordinal_position) from information_schema.columns where table_schema='public' and table_name='ee01_measurement_snapshots';
select 'COLS_UNITS ' || string_agg(column_name, ',' order by ordinal_position) from information_schema.columns where table_schema='public' and table_name='ee01_source_units';
select 'COLS_REL ' || string_agg(column_name, ',' order by ordinal_position) from information_schema.columns where table_schema='public' and table_name='cq_manifest_releases';
select 'COLS_RCPT ' || string_agg(column_name, ',' order by ordinal_position) from information_schema.columns where table_schema='public' and table_name='cq_submission_receipts';
select 'COLS_CAMP ' || string_agg(column_name, ',' order by ordinal_position) from information_schema.columns where table_schema='public' and table_name='cq_campaigns';
