-- Label relationship edges with the domain whose authorization policy applies.
-- Existing edges remain in the general relationship domain for compatibility.
ALTER TABLE relationships
    ADD COLUMN domain text NOT NULL DEFAULT 'relationship';

CREATE INDEX idx_relationships_domain_status
    ON relationships(domain, status, verification);
