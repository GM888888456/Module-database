-- Mainline DB merge: port of akc/48h-unification 011_relationship_domains.sql.
-- Label relationship edges with the domain whose authorization policy applies.
-- Existing edges remain in the general relationship domain for compatibility.
--
-- The world-model mainline relationships table already carries status and
-- verification but no domain, so this is an additive column with the same
-- default and index as the akc branch. ADD COLUMN IF NOT EXISTS and
-- CREATE INDEX IF NOT EXISTS keep this migration idempotent.
ALTER TABLE relationships
    ADD COLUMN IF NOT EXISTS domain text NOT NULL DEFAULT 'relationship';

CREATE INDEX IF NOT EXISTS idx_relationships_domain_status
    ON relationships(domain, status, verification);
