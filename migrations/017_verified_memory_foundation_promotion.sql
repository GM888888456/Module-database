-- Controlled, scope-checked promotion from append-only Growth candidates into immutable Foundation.
-- The function is SECURITY DEFINER so the existing Foundation mutation guard remains closed
-- to ordinary runtime SQL. It independently checks the API principal's active scopes.

CREATE FUNCTION promote_confirmed_memory_to_foundation(
    p_source_memory_id uuid,
    p_owner_entity_id uuid,
    p_slot_id text,
    p_life_track text,
    p_source_ref text,
    p_idempotency_key text,
    p_request_hash text,
    p_event_start timestamptz,
    p_event_end timestamptz,
    p_age_start_month integer,
    p_age_end_month integer,
    p_review_note text,
    p_principal_id uuid
) RETURNS TABLE(memory_id uuid, promoted_verification text, recorded_at timestamptz)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    source_record record;
    target_period record;
    target_cell record;
    existing_record record;
    promotion_id uuid;
    target_precision text;
    effective_start timestamptz;
    effective_end timestamptz;
    effective_age_start integer;
    effective_age_end integer;
    effective_verification text;
    effective_participants uuid[];
    effective_domain text;
    scope_allowed boolean;
BEGIN
    SELECT EXISTS (
        SELECT 1
        FROM api_credentials c
        JOIN principals p ON p.id = c.principal_id
        WHERE c.principal_id = p_principal_id
          AND c.revoked_at IS NULL
          AND (c.expires_at IS NULL OR c.expires_at > now())
          AND p.enabled
          AND (
              'admin:*' = ANY(c.scopes)
              OR (
                  c.scopes @> ARRAY[
                      'data:write:memory',
                      'data:promote:foundation',
                      'data:confirm:user'
                  ]::text[]
                  AND (
                      'data:write:all' = ANY(c.scopes)
                      OR 'data:write:domain:life_history' = ANY(c.scopes)
                      OR EXISTS (
                          SELECT 1 FROM unnest(c.scopes) AS s(scope)
                          WHERE left(s.scope, length('data:write:domain:life_history.'))
                                = 'data:write:domain:life_history.'
                      )
                  )
              )
          )
    ) INTO scope_allowed;

    IF NOT scope_allowed THEN
        RAISE EXCEPTION 'foundation promotion scope required' USING ERRCODE = '42501';
    END IF;

    SELECT m.id, m.request_hash, m.verification, m.recorded_at
      INTO existing_record
      FROM memory_items AS m
     WHERE m.owner_entity_id = p_owner_entity_id
       AND m.idempotency_key = p_idempotency_key;

    IF FOUND THEN
        IF existing_record.request_hash <> p_request_hash THEN
            RAISE EXCEPTION 'idempotency key payload mismatch' USING ERRCODE = '23505';
        END IF;
        RETURN QUERY SELECT existing_record.id, existing_record.verification, existing_record.recorded_at;
        RETURN;
    END IF;

    SELECT m.*,
           coalesce(v.new_status, m.verification) AS effective_verification
      INTO source_record
      FROM memory_items m
      LEFT JOIN LATERAL (
          SELECT new_status
            FROM record_verification_events
           WHERE source_type = 'MEMORY' AND source_id = m.id
           ORDER BY occurred_at DESC LIMIT 1
      ) v ON true
     WHERE m.id = p_source_memory_id
       AND m.owner_entity_id = p_owner_entity_id
       AND m.deleted_at IS NULL
     FOR UPDATE OF m;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'source memory not found' USING ERRCODE = 'P0002';
    END IF;
    IF source_record.partition <> 'GROWTH'
       OR source_record.mutability NOT IN ('APPEND_ONLY','MUTABLE') THEN
        RAISE EXCEPTION 'source memory is not promotable' USING ERRCODE = '23514';
    END IF;
    IF source_record.effective_verification NOT IN ('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN') THEN
        RAISE EXCEPTION 'source memory is not user-confirmed' USING ERRCODE = '23514';
    END IF;
    IF source_record.visibility <> 'PRIVATE' THEN
        RAISE EXCEPTION 'only private memories can be promoted' USING ERRCODE = '42501';
    END IF;
    IF EXISTS (SELECT 1 FROM memory_items WHERE supersedes_id = p_source_memory_id) THEN
        RAISE EXCEPTION 'source memory already has a successor' USING ERRCODE = '23505';
    END IF;
    IF source_record.domain <> 'life_history'
       AND source_record.domain NOT LIKE 'life_history.%' THEN
        RAISE EXCEPTION 'only life-history memories can be promoted' USING ERRCODE = '42501';
    END IF;

    SELECT id, life_stage, precision, period_data, partition
      INTO target_period
      FROM life_history_periods
     WHERE owner_entity_id = p_owner_entity_id
       AND slot_id = p_slot_id
     FOR UPDATE;

    IF NOT FOUND OR target_period.partition <> 'FOUNDATION' THEN
        RAISE EXCEPTION 'target Foundation period not found' USING ERRCODE = 'P0002';
    END IF;
    IF target_period.life_stage NOT IN (
        'PRE_PRIMARY','PRIMARY','MIDDLE','HIGH','UNIVERSITY','EARLY_ADULT'
    ) THEN
        RAISE EXCEPTION 'target period is not part of the 0-25 Foundation' USING ERRCODE = '23514';
    END IF;
    IF source_record.life_stage NOT IN ('UNKNOWN', target_period.life_stage) THEN
        RAISE EXCEPTION 'source memory life stage conflicts with target period' USING ERRCODE = '23514';
    END IF;

    SELECT id, coverage_status, evidence_refs, event_ids
      INTO target_cell
      FROM life_history_period_coverage
     WHERE period_id = target_period.id
       AND life_track = p_life_track
     FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'target life-history track not found' USING ERRCODE = 'P0002';
    END IF;
    IF target_cell.coverage_status = 'NOT_APPLICABLE' THEN
        RAISE EXCEPTION 'target life-history track is marked not applicable' USING ERRCODE = '23514';
    END IF;

    IF target_period.precision IN ('UNSPECIFIED','UNKNOWN')
       OR (target_period.precision = 'DAY' AND p_event_start IS NULL) THEN
        target_precision := 'UNKNOWN';
    ELSE
        target_precision := target_period.precision;
    END IF;
    effective_start := CASE WHEN target_precision = 'DAY' THEN p_event_start ELSE NULL END;
    effective_end := CASE WHEN target_precision = 'DAY' THEN p_event_end ELSE NULL END;

    effective_age_start := p_age_start_month;
    effective_age_end := p_age_end_month;
    IF effective_age_start IS NULL
       AND coalesce(
           target_period.period_data->>'age_year',
           target_period.period_data->'period'->>'age_year'
       ) IS NOT NULL THEN
        effective_age_start := coalesce(
            target_period.period_data->>'age_year',
            target_period.period_data->'period'->>'age_year'
        )::integer * 12;
    END IF;
    IF effective_age_end IS NULL AND effective_age_start IS NOT NULL
       AND coalesce(
           target_period.period_data->>'age_year',
           target_period.period_data->'period'->>'age_year'
       ) IS NOT NULL THEN
        effective_age_end := effective_age_start + 11;
    END IF;
    IF effective_age_start IS NOT NULL AND effective_age_end IS NOT NULL
       AND effective_age_end < effective_age_start THEN
        RAISE EXCEPTION 'invalid age range' USING ERRCODE = '22023';
    END IF;

    promotion_id := gen_random_uuid();
    effective_participants := ARRAY(
        SELECT DISTINCT u.participant_id
        FROM unnest(array_prepend(p_owner_entity_id, source_record.participants)) AS u(participant_id)
    );
    effective_domain := source_record.domain;

    INSERT INTO memory_items(
        id, owner_entity_id, memory_type, domain, title, summary, content,
        event_precision, event_start, event_end, clarity, importance,
        emotional_context, participants, partition, visibility, verification,
        confidence, source_type, source_ref, created_by, idempotency_key,
        request_hash, revision, supersedes_id, life_stage, life_track, event_category,
        age_start_month, age_end_month, mutability
    ) VALUES (
        promotion_id, p_owner_entity_id, source_record.memory_type, effective_domain,
        source_record.title, source_record.summary, source_record.content,
        target_precision, effective_start, effective_end, source_record.clarity,
        source_record.importance, source_record.emotional_context, effective_participants,
        'FOUNDATION','PRIVATE',source_record.effective_verification,
        source_record.confidence,'FOUNDATION_PROMOTION',p_source_ref,p_principal_id,
        p_idempotency_key,p_request_hash,source_record.revision + 1,p_source_memory_id,
        target_period.life_stage,p_life_track,source_record.event_category,
        effective_age_start,effective_age_end,'IMMUTABLE'
    );

    INSERT INTO retrieval_documents(
        source_type, source_id, domain, title, body, partition, visibility,
        verification, source_ref, entity_ids, valid_from, valid_to, confidence,
        mutability, life_stage, life_track, event_category,
        age_start_month, age_end_month
    ) VALUES (
        'MEMORY',promotion_id,effective_domain,
        coalesce(source_record.title, source_record.memory_type),
        concat_ws(' ',source_record.summary,source_record.content),
        'FOUNDATION','PRIVATE',source_record.effective_verification,p_source_ref,
        effective_participants,effective_start,effective_end,source_record.confidence,
        'IMMUTABLE',target_period.life_stage,p_life_track,source_record.event_category,
        effective_age_start,effective_age_end
    );

    INSERT INTO record_verification_events(
        source_type, source_id, previous_status, new_status, actor_id, reason, source_ref
    ) VALUES (
        'MEMORY',p_source_memory_id,source_record.effective_verification,'SUPERSEDED',
        p_principal_id,'Promoted to immutable Foundation memory ' || promotion_id::text,p_source_ref
    );

    UPDATE life_history_period_coverage
       SET coverage_status = 'USER_CONFIRMED',
           evidence_refs = ARRAY(
               SELECT DISTINCT u.item
               FROM unnest(coalesce(target_cell.evidence_refs, ARRAY[]::text[]) || ARRAY[p_source_ref]) AS u(item)
           ),
           event_ids = ARRAY(
               SELECT DISTINCT u.item
               FROM unnest(coalesce(target_cell.event_ids, ARRAY[]::uuid[]) || ARRAY[promotion_id]) AS u(item)
           ),
           review_note = p_review_note,
           updated_by = p_principal_id,
           updated_at = now()
     WHERE id = target_cell.id;

    INSERT INTO audit_events(
        principal_id, action, resource_type, resource_id, outcome, request_id, metadata
    ) VALUES (
        p_principal_id,'PROMOTE','MEMORY',promotion_id,'ALLOW',gen_random_uuid()::text,
        jsonb_build_object(
            'source_memory_id',p_source_memory_id,
            'slot_id',p_slot_id,
            'life_track',p_life_track,
            'partition','FOUNDATION',
            'verification',source_record.effective_verification
        )
    );

    RETURN QUERY
    SELECT m.id, m.verification, m.recorded_at
    FROM memory_items m
    WHERE m.id = promotion_id;
END;
$$;

-- Only the API's least-privilege database role may invoke this SECURITY DEFINER function.
-- The API route authenticates the bearer credential and supplies the verified principal ID.
REVOKE ALL ON FUNCTION promote_confirmed_memory_to_foundation(
    uuid,uuid,text,text,text,text,text,timestamptz,timestamptz,integer,integer,text,uuid
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION promote_confirmed_memory_to_foundation(
    uuid,uuid,text,text,text,text,text,timestamptz,timestamptz,integer,integer,text,uuid
) TO amo_data_runtime;
