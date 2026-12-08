-- Running totals of detected objects, one row per object class.
-- The primary key guarantees a class is stored once, which the upsert in
-- CountPostgresRepo.update_values relies on.
CREATE TABLE IF NOT EXISTS object_counts (
    object_class TEXT   PRIMARY KEY,
    count        BIGINT NOT NULL CHECK (count >= 0)
);
