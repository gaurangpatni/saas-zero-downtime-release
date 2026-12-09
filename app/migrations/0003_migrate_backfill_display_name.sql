-- 0003 MIGRATE (release 1.5.0, step 2 of 3).
-- Copy existing names into the new column. Rows that release 1.4.0 writes
-- after this point still have display_name NULL; release 1.5.0 reads
-- COALESCE(display_name, name), and 0004 backfills again before it
-- contracts. For a large table, run this in batches of a few thousand rows.

SET LOCAL lock_timeout = '5s';

UPDATE workspaces
   SET display_name = name
 WHERE display_name IS NULL;
