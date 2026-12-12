-- data_v4.db
CREATE TABLE platform_stats (
	id INTEGER NOT NULL, 
	timestamp DATETIME NOT NULL, 
	platform_id VARCHAR NOT NULL, 
	platform_type VARCHAR NOT NULL, 
	count INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uix_platform_stats UNIQUE (timestamp, platform_id, platform_type)
);
CREATE TABLE provider_stats (
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	id INTEGER NOT NULL, 
	agent_type VARCHAR NOT NULL, 
	status VARCHAR NOT NULL, 
	umo VARCHAR NOT NULL, 
	conversation_id VARCHAR, 
	provider_id VARCHAR NOT NULL, 
	provider_model VARCHAR, 
	token_input_other INTEGER NOT NULL, 
	token_input_cached INTEGER NOT NULL, 
	token_output INTEGER NOT NULL, 
	start_time FLOAT NOT NULL, 
	end_time FLOAT NOT NULL, 
	time_to_first_token FLOAT NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE persona_folders (
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	id INTEGER NOT NULL, 
	folder_id VARCHAR(36) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	parent_id VARCHAR(36), 
	description TEXT, 
	sort_order INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uix_persona_folder_id UNIQUE (folder_id), 
	UNIQUE (folder_id)
);
CREATE TABLE personas (
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	id INTEGER NOT NULL, 
	persona_id VARCHAR(255) NOT NULL, 
	system_prompt TEXT NOT NULL, 
	begin_dialogs JSON, 
	tools JSON, 
	skills JSON, 
	custom_error_message TEXT, 
	folder_id VARCHAR(36), 
	sort_order INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uix_persona_id UNIQUE (persona_id)
);
CREATE TABLE cron_jobs (
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	id INTEGER NOT NULL, 
	job_id VARCHAR(64) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	description TEXT, 
	job_type VARCHAR(32) NOT NULL, 
	cron_expression VARCHAR(255), 
	timezone VARCHAR(64), 
	payload JSON NOT NULL, 
	enabled BOOLEAN NOT NULL, 
	persistent BOOLEAN NOT NULL, 
	run_once BOOLEAN NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	last_run_at DATETIME, 
	next_run_time DATETIME, 
	last_error TEXT, 
	PRIMARY KEY (id), 
	UNIQUE (job_id)
);
CREATE TABLE preferences (
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	id INTEGER NOT NULL, 
	scope VARCHAR NOT NULL, 
	scope_id VARCHAR NOT NULL, 
	"key" VARCHAR NOT NULL, 
	value JSON NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uix_preference_scope_scope_id_key UNIQUE (scope, scope_id, "key")
);
CREATE TABLE platform_message_history (
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	id INTEGER NOT NULL, 
	platform_id VARCHAR NOT NULL, 
	user_id VARCHAR NOT NULL, 
	sender_id VARCHAR, 
	sender_name VARCHAR, 
	content JSON NOT NULL, 
	turn_id VARCHAR, is_active BOOLEAN NOT NULL DEFAULT 1, context_event_id VARCHAR, llm_checkpoint_id VARCHAR DEFAULT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE webchat_threads (
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	id INTEGER NOT NULL, 
	thread_id VARCHAR(36) NOT NULL, 
	creator VARCHAR NOT NULL, 
	parent_session_id VARCHAR NOT NULL, 
	parent_message_id INTEGER NOT NULL, 
	base_event_id VARCHAR NOT NULL, 
	selected_text TEXT NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uix_webchat_thread_id UNIQUE (thread_id), 
	UNIQUE (thread_id)
);
CREATE TABLE platform_sessions (
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	inner_id INTEGER NOT NULL, 
	session_id VARCHAR(100) NOT NULL, 
	platform_id VARCHAR NOT NULL, 
	creator VARCHAR NOT NULL, 
	display_name VARCHAR(255), 
	is_group INTEGER NOT NULL, 
	PRIMARY KEY (inner_id), 
	CONSTRAINT uix_platform_session_id UNIQUE (session_id), 
	UNIQUE (session_id)
);
CREATE TABLE umo_aliases (
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	id INTEGER NOT NULL, 
	umo VARCHAR(512) NOT NULL, 
	creator_sender_id VARCHAR(255) NOT NULL, 
	auto_name VARCHAR(255), 
	user_alias VARCHAR(255), 
	PRIMARY KEY (id), 
	CONSTRAINT uix_umo_alias_umo UNIQUE (umo)
);
CREATE TABLE umo_senders (
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	id INTEGER NOT NULL, 
	umo VARCHAR(512) NOT NULL, 
	sender_id VARCHAR(255) NOT NULL, 
	sender_name VARCHAR(255) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uix_umo_sender UNIQUE (umo, sender_id)
);
CREATE TABLE attachments (
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	inner_attachment_id INTEGER NOT NULL, 
	attachment_id VARCHAR(36) NOT NULL, 
	path VARCHAR NOT NULL, 
	type VARCHAR NOT NULL, 
	mime_type VARCHAR NOT NULL, 
	PRIMARY KEY (inner_attachment_id), 
	CONSTRAINT uix_attachment_id UNIQUE (attachment_id), 
	UNIQUE (attachment_id)
);
CREATE TABLE api_keys (
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	inner_id INTEGER NOT NULL, 
	key_id VARCHAR(36) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	key_hash VARCHAR(128) NOT NULL, 
	key_prefix VARCHAR(24) NOT NULL, 
	scopes JSON, 
	created_by VARCHAR(255) NOT NULL, 
	last_used_at DATETIME, 
	expires_at DATETIME, 
	revoked_at DATETIME, 
	PRIMARY KEY (inner_id), 
	CONSTRAINT uix_api_key_id UNIQUE (key_id), 
	CONSTRAINT uix_api_key_hash UNIQUE (key_hash), 
	UNIQUE (key_id), 
	UNIQUE (key_hash)
);
CREATE TABLE dashboard_trusted_devices (
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	id INTEGER NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	totp_secret_hash VARCHAR(64) NOT NULL, 
	expires_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE chatui_projects (
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	inner_id INTEGER NOT NULL, 
	project_id VARCHAR(36) NOT NULL, 
	creator VARCHAR NOT NULL, 
	emoji VARCHAR(10), 
	title VARCHAR(255) NOT NULL, 
	description VARCHAR(1000), 
	workspace_type VARCHAR(32) NOT NULL, 
	workspace_path VARCHAR(1024), 
	PRIMARY KEY (inner_id), 
	CONSTRAINT uix_chatui_project_id UNIQUE (project_id), 
	UNIQUE (project_id)
);
CREATE TABLE session_project_relations (
	id INTEGER NOT NULL, 
	session_id VARCHAR(100) NOT NULL, 
	project_id VARCHAR(36) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uix_session_project_relation UNIQUE (session_id)
);
CREATE TABLE command_configs (
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	handler_full_name VARCHAR(512) NOT NULL, 
	plugin_name VARCHAR(255) NOT NULL, 
	module_path VARCHAR(255) NOT NULL, 
	original_command VARCHAR(255) NOT NULL, 
	resolved_command VARCHAR(255), 
	enabled BOOLEAN NOT NULL, 
	keep_original_alias BOOLEAN NOT NULL, 
	conflict_key VARCHAR(255), 
	resolution_strategy VARCHAR(64), 
	note TEXT, 
	extra_data JSON, 
	auto_managed BOOLEAN NOT NULL, 
	PRIMARY KEY (handler_full_name)
);
CREATE TABLE command_conflicts (
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	id INTEGER NOT NULL, 
	conflict_key VARCHAR(255) NOT NULL, 
	handler_full_name VARCHAR(512) NOT NULL, 
	plugin_name VARCHAR(255) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	resolution VARCHAR(64), 
	resolved_command VARCHAR(255), 
	note TEXT, 
	extra_data JSON, 
	auto_generated BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uix_conflict_handler UNIQUE (conflict_key, handler_full_name)
);
CREATE TABLE button_callbacks (token TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE sqlite_stat1(tbl,idx,stat);
CREATE INDEX ix_provider_stats_status ON provider_stats (status);
CREATE INDEX ix_provider_stats_provider_id ON provider_stats (provider_id);
CREATE INDEX ix_provider_stats_provider_model ON provider_stats (provider_model);
CREATE INDEX ix_provider_stats_agent_type ON provider_stats (agent_type);
CREATE INDEX ix_provider_stats_conversation_id ON provider_stats (conversation_id);
CREATE INDEX ix_provider_stats_umo ON provider_stats (umo);
CREATE INDEX ix_platform_message_history_llm_checkpoint_id ON platform_message_history (turn_id);
CREATE INDEX ix_platform_message_history_platform_user_id ON platform_message_history (platform_id, user_id, id);
CREATE INDEX ix_webchat_threads_parent_session_id ON webchat_threads (parent_session_id);
CREATE INDEX ix_webchat_threads_base_checkpoint_id ON webchat_threads (base_event_id);
CREATE INDEX ix_webchat_threads_creator ON webchat_threads (creator);
CREATE INDEX ix_webchat_threads_parent_message_id ON webchat_threads (parent_message_id);
CREATE UNIQUE INDEX ix_dashboard_trusted_devices_token_hash ON dashboard_trusted_devices (token_hash);
CREATE INDEX ix_dashboard_trusted_devices_expires_at ON dashboard_trusted_devices (expires_at);
CREATE INDEX ix_dashboard_trusted_devices_totp_secret_hash ON dashboard_trusted_devices (totp_secret_hash);
CREATE TABLE agent_configs (
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	config_id VARCHAR NOT NULL, 
	name VARCHAR(128) NOT NULL, 
	description TEXT NOT NULL, 
	enabled BOOLEAN NOT NULL, 
	runtime VARCHAR NOT NULL, 
	config JSON NOT NULL, 
	PRIMARY KEY (config_id)
);
CREATE TABLE chat_request_stats (
	id INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	provider_id VARCHAR NOT NULL, 
	provider_model VARCHAR NOT NULL, 
	umo VARCHAR, 
	conversation_id VARCHAR, 
	plugin_id VARCHAR, 
	status VARCHAR NOT NULL, 
	token_input_other INTEGER, 
	token_input_cached INTEGER, 
	token_output INTEGER, 
	duration FLOAT NOT NULL, 
	time_to_first_token FLOAT, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_chat_request_stats_umo ON chat_request_stats (umo);
CREATE INDEX ix_chat_request_stats_conversation_id ON chat_request_stats (conversation_id);
CREATE INDEX ix_chat_request_stats_created_at ON chat_request_stats (created_at);
CREATE TABLE conversations_v3 (
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	id INTEGER NOT NULL, 
	conversation_id VARCHAR NOT NULL, 
	platform_id VARCHAR NOT NULL, 
	umo VARCHAR NOT NULL, 
	title VARCHAR, 
	persona_id VARCHAR, 
	PRIMARY KEY (id), 
	UNIQUE (conversation_id)
);
CREATE INDEX ix_conversations_v3_platform_created_id ON conversations_v3 (platform_id, created_at, id);
CREATE INDEX ix_conversations_v3_umo ON conversations_v3 (umo);
CREATE INDEX ix_conversations_v3_created_id ON conversations_v3 (created_at, id);
CREATE TABLE interactive_views (
	id VARCHAR NOT NULL, 
	owner VARCHAR NOT NULL, 
	session_id VARCHAR NOT NULL, 
	platform_id VARCHAR NOT NULL, 
	history_platform_id VARCHAR NOT NULL, 
	module VARCHAR NOT NULL, 
	name VARCHAR NOT NULL, 
	version INTEGER NOT NULL, 
	revision INTEGER NOT NULL, 
	data TEXT NOT NULL, 
	text TEXT NOT NULL, 
	message_id VARCHAR, 
	run_id VARCHAR NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE interactive_view_actions (
	view_id VARCHAR NOT NULL, 
	id VARCHAR NOT NULL, 
	request TEXT NOT NULL, 
	started FLOAT NOT NULL, 
	status VARCHAR NOT NULL, 
	result TEXT, 
	PRIMARY KEY (view_id, id)
);
CREATE TABLE conversation_events (
	conversation_ref INTEGER NOT NULL, 
	seq BIGINT NOT NULL, 
	event_id VARCHAR NOT NULL, 
	type VARCHAR NOT NULL, 
	version INTEGER NOT NULL, 
	payload JSON, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (conversation_ref, seq), 
	CHECK (seq > 0), 
	CHECK (version > 0), 
	FOREIGN KEY(conversation_ref) REFERENCES conversations_v3 (id), 
	UNIQUE (event_id)
);
CREATE INDEX ix_conversation_events_type_seq ON conversation_events (conversation_ref, type, seq);
CREATE INDEX ix_conversation_events_context_seq ON conversation_events (conversation_ref, seq) WHERE type IN ('message.appended', 'context.rebased');
CREATE INDEX ix_platform_message_history_turn_id ON platform_message_history (turn_id);
CREATE INDEX ix_platform_message_history_context_event_id ON platform_message_history (context_event_id);
CREATE INDEX ix_context_plugin_live
            ON conversation_events(conversation_ref,seq)
            WHERE type='context.rebased' AND json_extract(payload,'$.origin')='plugin'
                AND payload IS NOT NULL;
CREATE INDEX ix_context_snapshot_source
            ON conversation_events(conversation_ref,json_extract(payload,'$.source_event_id'))
            WHERE type='context.rebased' AND json_extract(payload,'$.reason')='snapshot'
                AND json_extract(payload,'$.origin')='system';
CREATE INDEX ix_context_turn_started
                ON conversation_events(conversation_ref,json_extract(payload,'$.base_leaf_event_id'))
                WHERE type='turn.started';
CREATE INDEX ix_context_request_started
                ON conversation_events(conversation_ref,json_extract(payload,'$.context_leaf_event_id'))
                WHERE type='request.started';
CREATE INDEX ix_context_turn_finished
                ON conversation_events(conversation_ref,json_extract(payload,'$.turn_id'))
                WHERE type='turn.finished';
CREATE INDEX ix_context_request_finished
                ON conversation_events(conversation_ref,json_extract(payload,'$.request_id'))
                WHERE type='request.finished';
-- memory.db
CREATE TABLE memories (
  id TEXT PRIMARY KEY, owner_entity_id TEXT DEFAULT '', content TEXT NOT NULL,
  category TEXT DEFAULT 'general', domain TEXT DEFAULT 'general',
  memory_type TEXT DEFAULT 'general', verification TEXT DEFAULT 'UNCONFIRMED',
  scope_type TEXT DEFAULT 'private', visibility TEXT DEFAULT 'RELATIONSHIP',
  life_stage TEXT DEFAULT 'UNKNOWN', event_start TEXT DEFAULT '', event_end TEXT DEFAULT '',
  participants TEXT DEFAULT '[]', extra TEXT DEFAULT '{}', created_at REAL DEFAULT 0
);
CREATE INDEX idx_mem_owner ON memories(owner_entity_id);
CREATE TABLE entities (
  id TEXT PRIMARY KEY, canonical_name TEXT, entity_type TEXT DEFAULT 'person',
  owner_entity_id TEXT DEFAULT '', extra TEXT DEFAULT '{}', created_at REAL DEFAULT 0
);
CREATE INDEX idx_ent_name ON entities(canonical_name);
CREATE TABLE relationships (
  id TEXT PRIMARY KEY, a TEXT, b TEXT, rel TEXT, extra TEXT DEFAULT '{}',
  owner_entity_id TEXT DEFAULT '', created_at REAL DEFAULT 0
);
CREATE TABLE facts (
  id TEXT PRIMARY KEY, subject TEXT, predicate TEXT, object TEXT,
  owner_entity_id TEXT DEFAULT '', extra TEXT DEFAULT '{}', created_at REAL DEFAULT 0
);
CREATE TABLE timeline_events (
  id TEXT PRIMARY KEY, event_id TEXT, owner_entity_id TEXT DEFAULT '',
  occurred_at TEXT DEFAULT '', title TEXT DEFAULT '', content TEXT DEFAULT '',
  life_stage TEXT DEFAULT 'UNKNOWN', extra TEXT DEFAULT '{}', created_at REAL DEFAULT 0
);
CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE memory_events (
  id TEXT PRIMARY KEY, event_type TEXT, captured_at TEXT DEFAULT '',
  channel TEXT DEFAULT '', role TEXT DEFAULT '', text TEXT DEFAULT '',
  unified_msg_origin TEXT DEFAULT '', message_id TEXT DEFAULT '',
  source_plugin TEXT DEFAULT '', dedup_key TEXT DEFAULT '', category TEXT DEFAULT '',
  owner_entity_id TEXT DEFAULT '', extra TEXT DEFAULT '{}', created_at REAL DEFAULT 0
);
CREATE INDEX idx_events_umo ON memory_events(unified_msg_origin);
-- relationship.db
CREATE TABLE people (
                    person_id TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    aliases TEXT NOT NULL DEFAULT '[]',
                    entity_type TEXT NOT NULL DEFAULT 'person',
                    attributes TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
CREATE TABLE relationships (
                    relation_id TEXT PRIMARY KEY,
                    subject_id TEXT NOT NULL REFERENCES people(person_id) ON DELETE CASCADE,
                    object_id TEXT NOT NULL REFERENCES people(person_id) ON DELETE CASCADE,
                    relation_type TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    familiarity REAL NOT NULL DEFAULT 0,
                    trust REAL NOT NULL DEFAULT 0,
                    confidence REAL NOT NULL DEFAULT 1,
                    source TEXT NOT NULL DEFAULT 'manual',
                    note TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    UNIQUE(subject_id, object_id, relation_type)
                );
CREATE INDEX idx_relationship_subject ON relationships(subject_id);
CREATE INDEX idx_relationship_object ON relationships(object_id);
CREATE TABLE interactions (
                    interaction_id TEXT PRIMARY KEY,
                    person_id TEXT NOT NULL REFERENCES people(person_id) ON DELETE CASCADE,
                    occurred_at REAL NOT NULL,
                    channel TEXT NOT NULL DEFAULT '',
                    kind TEXT NOT NULL DEFAULT 'conversation',
                    summary TEXT NOT NULL DEFAULT '',
                    sentiment REAL,
                    source_event_id TEXT UNIQUE,
                    metadata TEXT NOT NULL DEFAULT '{}'
                );
CREATE INDEX idx_interactions_person_time
                    ON interactions(person_id, occurred_at DESC);
CREATE TABLE social_events (
                    event_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    event_type TEXT NOT NULL DEFAULT 'social',
                    starts_at REAL,
                    ends_at REAL,
                    location TEXT NOT NULL DEFAULT '',
                    participant_ids TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'planned',
                    metadata TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
CREATE TABLE relationship_history (
                    history_id TEXT PRIMARY KEY,
                    subject_id TEXT NOT NULL,
                    object_id TEXT NOT NULL,
                    event_type TEXT NOT NULL DEFAULT 'INTERACTION',
                    summary TEXT NOT NULL DEFAULT '',
                    trust_delta REAL,
                    intimacy_delta REAL,
                    evidence TEXT NOT NULL DEFAULT '',
                    trust_after REAL,
                    source_event_id TEXT,
                    recorded_at REAL NOT NULL
                );
CREATE INDEX idx_relationship_history_pair
                    ON relationship_history(subject_id, object_id, recorded_at DESC);
-- amo_forever.db
CREATE TABLE profiles (
                    uid TEXT PRIMARY KEY,
                    name TEXT DEFAULT '',
                    alias TEXT DEFAULT '',
                    birthday TEXT DEFAULT '',
                    relation TEXT DEFAULT '普通',
                    affection INTEGER DEFAULT 10,
                    notes TEXT DEFAULT '',
                    platform TEXT DEFAULT '',
                    private_umo TEXT DEFAULT '',
                    last_group TEXT DEFAULT '',
                    first_seen REAL DEFAULT 0,
                    last_seen REAL DEFAULT 0,
                    msg_count INTEGER DEFAULT 0,
                    last_proactive REAL DEFAULT 0,
                    proactive_day TEXT DEFAULT '',
                    proactive_count INTEGER DEFAULT 0,
                    relation_at REAL DEFAULT 0,
                    is_admin INTEGER DEFAULT 0,
                    profile_updated_at REAL DEFAULT 0
                );
CREATE TABLE messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    umo TEXT DEFAULT '',
                    uid TEXT DEFAULT '',
                    name TEXT DEFAULT '',
                    role TEXT DEFAULT 'user',
                    content TEXT DEFAULT '',
                    created_at REAL DEFAULT 0
                );
CREATE TABLE sqlite_sequence(name,seq);
CREATE INDEX idx_msg_umo ON messages(umo);
CREATE TABLE kv (
                    key TEXT PRIMARY KEY,
                    value TEXT DEFAULT '',
                    updated REAL DEFAULT 0
                );
CREATE TABLE schedule (
                    day TEXT PRIMARY KEY,
                    items TEXT DEFAULT '[]',
                    updated REAL DEFAULT 0
                );
CREATE TABLE schedule_diary (
                    day TEXT DEFAULT '',
                    hour TEXT DEFAULT '',
                    text TEXT DEFAULT '',
                    updated REAL DEFAULT 0,
                    PRIMARY KEY(day, hour)
                );
CREATE TABLE proactive_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    uid TEXT DEFAULT '',
                    kind TEXT DEFAULT '',
                    content TEXT DEFAULT '',
                    created REAL DEFAULT 0
                );
CREATE TABLE dialects (
                    term TEXT PRIMARY KEY,
                    meaning TEXT DEFAULT '',
                    region TEXT DEFAULT '',
                    example TEXT DEFAULT ''
                );
CREATE TABLE token_usage (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL DEFAULT 0,
                    kind TEXT DEFAULT '',
                    model TEXT DEFAULT '',
                    input_other INTEGER DEFAULT 0,
                    input_cached INTEGER DEFAULT 0,
                    output INTEGER DEFAULT 0
                );
CREATE TABLE relation_network (
                    a_uid TEXT NOT NULL,
                    b_uid TEXT NOT NULL,
                    relation TEXT DEFAULT '朋友',
                    note TEXT DEFAULT '',
                    updated_at REAL DEFAULT 0,
                    PRIMARY KEY(a_uid, b_uid)
                );
CREATE TABLE memory_state (
    uid TEXT NOT NULL,
    topic TEXT NOT NULL,
    slot TEXT NOT NULL,
    value TEXT DEFAULT '',
    label TEXT DEFAULT '',
    status TEXT DEFAULT '',
    confidence REAL DEFAULT 0,
    validity TEXT DEFAULT 'current',
    source TEXT DEFAULT '',
    evidence TEXT DEFAULT '',
    updated_at REAL DEFAULT 0,
    last_seen_at REAL DEFAULT 0,
    expires_at REAL DEFAULT 0,
    previous_value TEXT DEFAULT '',
    memory_ids TEXT DEFAULT '[]', source_message_id TEXT DEFAULT '', valid_from REAL DEFAULT 0, valid_to REAL DEFAULT 0,
    PRIMARY KEY(uid, topic, slot)
);
CREATE TABLE memory_state_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uid TEXT NOT NULL,
    topic TEXT NOT NULL,
    slot TEXT NOT NULL,
    old_value TEXT DEFAULT '',
    new_value TEXT DEFAULT '',
    old_status TEXT DEFAULT '',
    new_status TEXT DEFAULT '',
    reason TEXT DEFAULT '',
    evidence TEXT DEFAULT '',
    at REAL DEFAULT 0
, valid_from REAL DEFAULT 0, valid_to REAL DEFAULT 0, source_message_id TEXT DEFAULT '');
CREATE INDEX idx_state_history ON memory_state_history(uid, at DESC);
CREATE TABLE memory_state_evidence (
    uid TEXT NOT NULL,
    topic TEXT NOT NULL,
    slot TEXT NOT NULL,
    value TEXT DEFAULT '',
    count INTEGER DEFAULT 0,
    first_at REAL DEFAULT 0,
    last_at REAL DEFAULT 0,
    evidence TEXT DEFAULT '',
    PRIMARY KEY(uid, topic, slot, value)
);
