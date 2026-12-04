-- Beacon schema v3 (2026-12-04): one coarse bucket saying how long ago the
-- install sent its first beacon ("new", "d1", "d2_6", "d7_13", "d14_29",
-- "d30plus", or "legacy" for installs that beaconed before v3 and whose
-- first date is unknown). Computed client-side from a local date file; no
-- identifier. Lets the stats page count new installs per day and how many
-- are still running a day and a week later. Older rows stay NULL.
ALTER TABLE opens ADD COLUMN install_age TEXT;
