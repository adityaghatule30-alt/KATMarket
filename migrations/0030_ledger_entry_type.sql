-- V40 fix: widen ledger entry_type for reward types.
ALTER TABLE coin_ledger ALTER COLUMN entry_type TYPE VARCHAR(64);
SELECT 1;
