-- MASTER RELATIONAL DATABASE SCHEMA FOR OMNI CREATOR DISCOVERY & STRATEGIC INTELLIGENCE
-- Configured for high-throughput, atomic safety and zero-license-cost operation
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;
PRAGMA synchronous = NORMAL;

-- 1. MASTER CREATOR ENTITY (Immutable UUID-based Identity)
CREATE TABLE IF NOT EXISTS creators (
    creator_id VARCHAR(36) PRIMARY KEY, -- Immutable UUIDv7 / UUID4
    canonical_name TEXT NOT NULL,
    first_name VARCHAR(64),
    account_type VARCHAR(32) DEFAULT 'CREATOR', -- CREATOR, MEDIA_BRAND, COMMUNITY, COMPANY
    full_public_business_name TEXT,
    business_entity_name TEXT,
    business_entity_type VARCHAR(32), -- LLC, GmbH, Sole Proprietor
    business_country VARCHAR(4),
    management_agency TEXT,
    management_contact_url TEXT,
    parent_brand TEXT,
    overall_status VARCHAR(24) DEFAULT 'ACTIVE',
    -- Recursive Discovery & Provenance Fields
    discovery_parent_id VARCHAR(36),
    discovery_root_keyword TEXT,
    discovery_depth INTEGER DEFAULT 0,
    discovery_path TEXT, -- JSON breadcrumb array
    network_expansion_yield INTEGER DEFAULT 0,
    discovery_source_confidence REAL DEFAULT 1.0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_creators_canonical_name ON creators(canonical_name);

-- 2. PLATFORM ACCOUNTS (Konten pro Plattform: YouTube, X, Substack, Insta, etc.)
CREATE TABLE IF NOT EXISTS creator_platform_accounts (
    account_id VARCHAR(128) PRIMARY KEY, -- e.g. "yt_UCxgAuX3XZROujMmGphN_scA"
    creator_id VARCHAR(36) NOT NULL,
    platform VARCHAR(32) NOT NULL, -- YouTube, Instagram, Reddit, Substack, Telegram, etc.
    platform_native_id TEXT, -- e.g. Channel ID "UC..." or Reddit username
    handle VARCHAR(128),
    canonical_url TEXT NOT NULL,
    avatar_url TEXT,
    banner_url TEXT,
    verified_badge INTEGER DEFAULT 0,
    primary_language VARCHAR(8),
    account_creation_date TEXT,
    account_age_days INTEGER,
    identity_match_confidence REAL DEFAULT 1.0,
    first_discovered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_crawled_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(creator_id) REFERENCES creators(creator_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_acc_creator_id ON creator_platform_accounts(creator_id);
CREATE INDEX IF NOT EXISTS idx_acc_platform ON creator_platform_accounts(platform);
CREATE INDEX IF NOT EXISTS idx_acc_handle ON creator_platform_accounts(handle);

-- 3. PERFORMANCE SNAPSHOTS (Zeitreihen-Messungen mit p25, Median, p75, p90)
CREATE TABLE IF NOT EXISTS creator_performance_snapshots (
    snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id VARCHAR(128) NOT NULL,
    captured_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    follower_count BIGINT,
    total_views BIGINT,
    total_content_count INTEGER,
    recent_avg_views INTEGER,
    recent_median_views INTEGER,
    recent_min_views INTEGER,
    recent_max_views INTEGER,
    views_p25 INTEGER,
    views_p75 INTEGER,
    views_p90 INTEGER,
    views_standard_deviation REAL,
    views_to_sub_ratio REAL,
    audience_reach_grade VARCHAR(8), -- A, B, C, DEAD (Reichweiten-Kategorie)
    audience_authenticity VARCHAR(16) DEFAULT 'UNKNOWN', -- Öffentliche Daten können keine Bot-Freiheit beweisen!
    long_form_avg_views INTEGER,
    short_form_avg_views INTEGER,
    livestream_avg_views INTEGER,
    recent_avg_likes INTEGER,
    recent_avg_comments INTEGER,
    likes_to_views_ratio REAL,
    comments_to_views_ratio REAL,
    engagement_rate_by_views REAL,
    last_content_date TEXT,
    days_since_last_content INTEGER,
    content_frequency_monthly REAL,
    activity_status VARCHAR(16) DEFAULT 'ACTIVE',
    performance_sample_size INTEGER,
    FOREIGN KEY(account_id) REFERENCES creator_platform_accounts(account_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_perf_acc ON creator_performance_snapshots(account_id);
CREATE INDEX IF NOT EXISTS idx_perf_date ON creator_performance_snapshots(captured_at);

-- 4. RECENT CONTENT ITEMS (Einzelne Videos, Posts, Newsletter-Ausgaben)
CREATE TABLE IF NOT EXISTS creator_content (
    content_id VARCHAR(128) PRIMARY KEY, -- e.g. "yt_vid_uy2JLqwiZpU"
    account_id VARCHAR(128) NOT NULL,
    platform_native_content_id TEXT,
    title TEXT NOT NULL,
    content_url TEXT NOT NULL,
    published_at TEXT,
    view_count BIGINT,
    like_count INTEGER,
    comment_count INTEGER,
    duration_seconds INTEGER,
    content_format VARCHAR(32), -- LONG_FORM, SHORT, LIVESTREAM, POST, NEWSLETTER
    description_snippet TEXT,
    detected_sponsors_json TEXT, -- JSON Array
    affiliate_links_json TEXT, -- JSON Array
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(account_id) REFERENCES creator_platform_accounts(account_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_content_acc ON creator_content(account_id);

-- 5. SEMANTIC TOPICS & TRADING RELEVANCE MATRIX
CREATE TABLE IF NOT EXISTS creator_topics (
    topic_id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_id VARCHAR(36) UNIQUE NOT NULL,
    prop_trading_relevance_score REAL,
    forex_relevance_score REAL,
    futures_relevance_score REAL,
    crypto_relevance_score REAL,
    investing_relevance_score REAL,
    quant_finance_relevance_score REAL,
    wealth_creation_score REAL,
    economics_relevance_score REAL,
    trading_psychology_score REAL,
    algorithmic_trading_score REAL,
    technical_analysis_score REAL,
    fundamental_analysis_score REAL,
    trading_asset_class VARCHAR(32), -- FUTURES, FOREX, CRYPTO, STOCKS_OPTIONS, MULTI_ASSET
    topic_distribution_json TEXT,
    dominant_keywords_json TEXT,
    semantic_similarity_score REAL,
    topic_classification_confidence REAL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(creator_id) REFERENCES creators(creator_id) ON DELETE CASCADE
);

-- 6. SPONSORING & AFFILIATE INTELLIGENCE
CREATE TABLE IF NOT EXISTS creator_sponsors (
    sponsor_id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_id VARCHAR(36) NOT NULL,
    account_id VARCHAR(128),
    sponsor_name VARCHAR(128) NOT NULL,
    sponsor_category VARCHAR(64), -- PROP_FIRM, BROKER, EXCHANGE, SOFTWARE
    is_prop_firm INTEGER DEFAULT 0,
    affiliate_code VARCHAR(64),
    affiliate_url TEXT,
    evidence_url TEXT,
    first_detected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_detected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    detection_confidence REAL DEFAULT 1.0,
    FOREIGN KEY(creator_id) REFERENCES creators(creator_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_sponsor_creator ON creator_sponsors(creator_id);
CREATE INDEX IF NOT EXISTS idx_sponsor_name ON creator_sponsors(sponsor_name);

-- 7. COMMERCIAL DNA & MONETIZATION
CREATE TABLE IF NOT EXISTS creator_products (
    product_id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_id VARCHAR(36) NOT NULL,
    product_category VARCHAR(64) NOT NULL, -- PAID_COMMUNITY, TRADING_COURSE, MENTORSHIP, SIGNALS, EA_INDICATOR, SOFTWARE
    platform_used VARCHAR(64), -- Whop, Skool, Gumroad, LaunchPass, Teachable, Patreon
    product_name TEXT,
    product_url TEXT,
    public_price REAL,
    member_count INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(creator_id) REFERENCES creators(creator_id) ON DELETE CASCADE
);

-- 8. BUSINESS CONTACTS (Bereinigte, verifizierte Kontaktkanäle)
CREATE TABLE IF NOT EXISTS creator_business_contacts (
    contact_id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_id VARCHAR(36) NOT NULL,
    account_id VARCHAR(128),
    contact_type VARCHAR(32) NOT NULL, -- EMAIL, CONTACT_PORTAL, MANAGEMENT_URL, TELEGRAM_DM
    contact_value TEXT NOT NULL,
    source_url TEXT NOT NULL,
    is_primary INTEGER DEFAULT 0,
    email_syntax_valid INTEGER,
    email_domain_has_mx INTEGER,
    verification_status VARCHAR(32) DEFAULT 'SYNTAX_VALIDATED', -- SYNTAX_VALIDATED, MX_CONFIRMED, UNVERIFIED, TECHNICAL_FEED_OWNER
    contact_purpose VARCHAR(64), -- PARTNERSHIP, BUSINESS_GENERAL, PRESS, TECHNICAL_HOSTING
    provenance VARCHAR(32) DEFAULT 'OBSERVED', -- OBSERVED, CALCULATED, ESTIMATED, INFERRED, SELF_REPORTED, VERIFIED, UNKNOWN
    confidence_score REAL DEFAULT 1.0,
    discovered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    verified_at TIMESTAMP,
    FOREIGN KEY(creator_id) REFERENCES creators(creator_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_contact_val ON creator_business_contacts(contact_value);
CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_creator_contact ON creator_business_contacts(creator_id, contact_value);

-- 9. PARTNERSHIP INVITATIONS & RECHTLICHE TRENNUNG (§ 7 UWG AUDIT)
-- Wichtig: Intent Score bedeutet NIEMALS automatische Versandfreigabe!
CREATE TABLE IF NOT EXISTS creator_partnership_invitations (
    invitation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_id VARCHAR(36) NOT NULL,
    account_id VARCHAR(128),
    partnership_intent_detected INTEGER DEFAULT 1,
    invitation_statement TEXT NOT NULL,
    proof_snippet TEXT NOT NULL,
    source_url TEXT NOT NULL,
    partnership_type VARCHAR(64),
    partnership_intent_score INTEGER NOT NULL,
    offer_scope_match VARCHAR(32) DEFAULT 'POSSIBLE_MATCH', -- DIRECT_MATCH, POSSIBLE_MATCH, UNLIKELY
    score_breakdown_json TEXT,
    detected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(creator_id) REFERENCES creators(creator_id) ON DELETE CASCADE
);

-- 10. RECHTLICHE COMPLIANCE & FREIGABESTATUS (Vollständig entkoppelt von Intent-Score!)
CREATE TABLE IF NOT EXISTS creator_legal_reviews (
    review_id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_id VARCHAR(36) UNIQUE NOT NULL,
    legal_category VARCHAR(16) DEFAULT 'YELLOW', -- GREEN, YELLOW, RED (Empfehlung)
    legal_review_status VARCHAR(32) DEFAULT 'PENDING_REVIEW', -- PENDING_REVIEW, APPROVED, REJECTED
    outreach_approved INTEGER DEFAULT 0, -- Streng 0 (False) als Default! Nur nach Freigabe 1.
    contact_permission_basis TEXT,
    do_not_contact INTEGER DEFAULT 0,
    opt_out_timestamp TIMESTAMP,
    contact_restriction_reason TEXT,
    reviewed_by TEXT,
    reviewed_at TIMESTAMP,
    FOREIGN KEY(creator_id) REFERENCES creators(creator_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_legal_approved ON creator_legal_reviews(outreach_approved);

-- 11. STRATEGIC SCORING & CREATOR-PROP-FIRM FIT
CREATE TABLE IF NOT EXISTS creator_scores (
    score_id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_id VARCHAR(36) UNIQUE NOT NULL,
    niche_relevance_score REAL,
    reach_score REAL,
    engagement_score REAL,
    commercial_alignment_score REAL,
    partnership_intent_score REAL,
    free_collaboration_fit_score REAL, -- Eignung für kostenlose Daten- & Content-Deals
    research_content_fit_score REAL,
    strategic_partner_score REAL,
    overall_lead_score REAL,
    lead_tier VARCHAR(8) DEFAULT 'B', -- S, A, B, C, D
    recommended_partnership_type VARCHAR(64),
    recommended_resource_type VARCHAR(64),
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(creator_id) REFERENCES creators(creator_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS creator_prop_firm_fit (
    fit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_id VARCHAR(36) NOT NULL,
    prop_firm_name VARCHAR(64) NOT NULL,
    fit_score REAL NOT NULL, -- 0.0 bis 100.0
    recommended_pitch TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(creator_id) REFERENCES creators(creator_id) ON DELETE CASCADE
);

-- 12. COMMUNITIES, NEWSLETTERS & WEBSITES
CREATE TABLE IF NOT EXISTS creator_communities (
    community_id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_id VARCHAR(36) NOT NULL,
    platform VARCHAR(32) NOT NULL, -- Telegram, Discord, Reddit, Whop, Skool
    community_name TEXT,
    community_url TEXT NOT NULL,
    member_count INTEGER,
    access_type VARCHAR(16) DEFAULT 'FREE', -- FREE, PAID
    external_links_allowed INTEGER,
    resource_sharing_allowed INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(creator_id) REFERENCES creators(creator_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS creator_newsletters (
    newsletter_id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_id VARCHAR(36) NOT NULL,
    platform VARCHAR(32) NOT NULL, -- Substack, Beehiiv, Ghost
    title TEXT NOT NULL,
    newsletter_url TEXT NOT NULL,
    subscriber_count INTEGER,
    frequency VARCHAR(32),
    accepts_submissions INTEGER,
    guest_content_allowed INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(creator_id) REFERENCES creators(creator_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS creator_websites (
    website_id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_id VARCHAR(36) NOT NULL,
    domain VARCHAR(128) NOT NULL,
    website_type VARCHAR(32),
    has_rss INTEGER,
    has_sitemap INTEGER,
    accepts_guest_posts INTEGER,
    has_comparison_pages INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(creator_id) REFERENCES creators(creator_id) ON DELETE CASCADE
);

-- 13. NETWORK EDGES (Creator Knowledge Graph)
CREATE TABLE IF NOT EXISTS creator_network_edges (
    edge_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_creator_id VARCHAR(36) NOT NULL,
    target_creator_id VARCHAR(36),
    edge_type VARCHAR(32) NOT NULL, -- LINKS_TO, CO_HOSTS, INTERVIEWED, RECOMMENDS, COMMUNITY_LINK
    target_url TEXT NOT NULL,
    target_platform VARCHAR(32),
    target_handle TEXT,
    confidence REAL DEFAULT 1.0,
    discovered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(source_creator_id) REFERENCES creators(creator_id) ON DELETE CASCADE
);

-- 14. KEYWORD TAXONOMY & DISCOVERY INTELLIGENCE
CREATE TABLE IF NOT EXISTS keyword_taxonomy (
    keyword_id INTEGER PRIMARY KEY AUTOINCREMENT,
    parent_category VARCHAR(64) NOT NULL, -- e.g. "PROP_TRADING", "FUTURES"
    keyword_term VARCHAR(128) UNIQUE NOT NULL,
    relevance_weight REAL DEFAULT 1.0,
    language VARCHAR(8) DEFAULT 'en',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS keyword_performance (
    keyword_id INTEGER PRIMARY KEY,
    search_count INTEGER DEFAULT 0,
    total_results_count INTEGER DEFAULT 0,
    unique_creators_found INTEGER DEFAULT 0,
    qualified_leads_count INTEGER DEFAULT 0,
    duplicate_ratio REAL DEFAULT 0.0,
    efficiency_score REAL DEFAULT 0.0,
    last_searched_at TIMESTAMP,
    FOREIGN KEY(keyword_id) REFERENCES keyword_taxonomy(keyword_id) ON DELETE CASCADE
);

-- 15. DISCOVERY PIPELINE, QUEUES & MONITORING
CREATE TABLE IF NOT EXISTS discovery_jobs (
    job_id VARCHAR(64) PRIMARY KEY,
    platform VARCHAR(32) NOT NULL,
    query_string TEXT NOT NULL,
    job_status VARCHAR(24) DEFAULT 'PENDING', -- PENDING, RUNNING, COMPLETED, FAILED
    results_found INTEGER DEFAULT 0,
    new_creators_discovered INTEGER DEFAULT 0,
    started_at TIMESTAMP,
    completed_at TIMESTAMP,
    error_message TEXT
);

CREATE TABLE IF NOT EXISTS dead_letter_queue (
    dlq_id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform VARCHAR(32) NOT NULL,
    target_identifier TEXT NOT NULL,
    failure_reason TEXT NOT NULL,
    retry_count INTEGER DEFAULT 0,
    first_failed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_failed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS checkpoints (
    platform VARCHAR(32) PRIMARY KEY,
    last_identifier TEXT NOT NULL,
    processed_count INTEGER DEFAULT 0,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    state_json TEXT
);

CREATE TABLE IF NOT EXISTS extraction_logs (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform VARCHAR(32) NOT NULL,
    target_url TEXT NOT NULL,
    duration_ms INTEGER,
    status VARCHAR(16) NOT NULL, -- SUCCESS, PARTIAL, FAILED
    error_code VARCHAR(32),
    fields_extracted_count INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
