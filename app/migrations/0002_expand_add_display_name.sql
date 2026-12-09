-- 0002 EXPAND (release 1.5.0, step 1 of 3).
-- Add the new column next to the old one. Nullable and without a default,
-- so PostgreSQL only updates the catalog: no table rewrite, and the
-- ACCESS EXCLUSIVE lock is held for milliseconds. lock_timeout makes the
-- migration give up (and the release stop) instead of queueing behind a
-- long query and blocking every request behind it.
-- Release 1.4.0 never selects this column (no SELECT *), so it keeps working.

SET LOCAL lock_timeout = '5s';

ALTER TABLE workspaces ADD COLUMN display_name text;
