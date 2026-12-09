-- 0004 CONTRACT (release 1.6.0, step 3 of 3). NOT part of release 1.5.0.
-- Drops the old column. Run it only when no running version reads `name`:
-- after 1.5.0 has been in production for the whole rollback window and
-- release 1.6.0 (which reads display_name only) is ready. Applying it while
-- 1.4.0 or 1.5.0 still serve traffic breaks them; scripts/release-self-test.sh
-- proves the release gate catches exactly that.
-- The migration runner skips files with "_contract_" in the name unless it
-- is called with --allow-contract.

SET LOCAL lock_timeout = '5s';

UPDATE workspaces
   SET display_name = name
 WHERE display_name IS NULL;

ALTER TABLE workspaces ALTER COLUMN display_name SET NOT NULL;
ALTER TABLE workspaces DROP COLUMN name;
