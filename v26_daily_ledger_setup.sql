-- Deployment draft only. NOT applied by preview or CI.
-- Requires existing stock_research schema and authorized database owner.
BEGIN;
CREATE TABLE stock_research.v26_daily_ledger (
    strategy_version text NOT NULL CHECK (strategy_version = 'v2.6.0'),
    asof_date date NOT NULL CHECK (asof_date >= DATE '2026-12-04'),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    payload jsonb NOT NULL,
    PRIMARY KEY (strategy_version, asof_date),
    CHECK (jsonb_typeof(payload) = 'object'),
    CHECK ((payload->>'version') IS NOT NULL AND payload->>'version' = strategy_version),
    CHECK ((payload->>'date') IS NOT NULL AND (payload->>'date')::date = asof_date),
    CHECK ((recorded_at AT TIME ZONE 'Asia/Taipei')::date = asof_date),
    CHECK ((recorded_at AT TIME ZONE 'Asia/Taipei')::time >= TIME '16:00')
);
ALTER TABLE stock_research.v26_daily_ledger ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON stock_research.v26_daily_ledger FROM PUBLIC, anon, authenticated;
COMMIT;
-- No browser/client grants. No update/delete in tracker. Owner access is privileged.
