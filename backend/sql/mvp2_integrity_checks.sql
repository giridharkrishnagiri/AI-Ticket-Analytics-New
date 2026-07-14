-- MVP2 data-integrity verification queries
-- Run in psql after ingesting a batch. Set the schema and batch id first.
--
--   \set batch_id 'PUT-UPLOAD-BATCH-UUID-HERE'
--   SET search_path TO ams_v2;
--
-- Each query mirrors a check shown in the Upload Center "Data Integrity" panel.

-- 1. Uploaded files vs. ingested files (should be equal).
SELECT
  count(*)                                        AS total_files,
  count(*) FILTER (WHERE status = 'INGESTED')     AS ingested_files,
  count(*) FILTER (WHERE status = 'FAILED')       AS failed_files
FROM uploaded_files
WHERE upload_batch_id = :'batch_id';

-- 2. Ingestion jobs: rows_processed should equal the raw rows actually stored.
SELECT
  j.id                AS ingestion_job_id,
  j.status,
  j.rows_processed,
  count(r.id)         AS raw_rows_stored
FROM ingestion_jobs j
LEFT JOIN ticket_raw_rows r ON r.uploaded_file_id = j.uploaded_file_id
WHERE j.upload_batch_id = :'batch_id'
GROUP BY j.id, j.status, j.rows_processed
ORDER BY j.created_at;

-- 3. Total raw rows for the batch.
SELECT count(*) AS total_raw_rows
FROM ticket_raw_rows
WHERE upload_batch_id = :'batch_id';

-- 4. Raw rows per uploaded file (reconcile against source file line counts).
SELECT
  uf.original_filename,
  count(r.id) AS raw_rows
FROM uploaded_files uf
LEFT JOIN ticket_raw_rows r ON r.uploaded_file_id = uf.id
WHERE uf.upload_batch_id = :'batch_id'
GROUP BY uf.original_filename, uf.created_at
ORDER BY uf.created_at;

-- 5. Rows with no detectable ticket number.
SELECT count(*) AS missing_ticket_id_rows
FROM ticket_raw_rows
WHERE upload_batch_id = :'batch_id'
  AND (raw_ticket_number IS NULL OR btrim(raw_ticket_number) = '');

-- 6. Duplicate ticket numbers within the batch.
SELECT raw_ticket_number, count(*) AS occurrences
FROM ticket_raw_rows
WHERE upload_batch_id = :'batch_id'
  AND raw_ticket_number IS NOT NULL AND raw_ticket_number <> ''
GROUP BY raw_ticket_number
HAVING count(*) > 1
ORDER BY occurrences DESC
LIMIT 100;

-- 7. Exact duplicate rows (identical content) within the batch.
SELECT count(*) AS duplicate_row_signatures
FROM (
  SELECT row_hash
  FROM ticket_raw_rows
  WHERE upload_batch_id = :'batch_id'
  GROUP BY row_hash
  HAVING count(*) > 1
) d;
