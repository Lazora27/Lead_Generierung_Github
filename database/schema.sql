-- Schema for Lead Generation & Partnership Intent Engine
-- Designed to store full audit logs for German UWG (§ 7 Abs. 2 Nr. 2 UWG) compliance

CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_name TEXT NOT NULL,
    platform TEXT NOT NULL,
    channel_or_profile_url TEXT,
    business_email TEXT NOT NULL,
    partnership_statement TEXT NOT NULL,
    source_url TEXT NOT NULL,
    proof_snippet TEXT,
    screenshot_path TEXT,
    discovery_date TEXT NOT NULL,
    partnership_type TEXT NOT NULL,
    partnership_intent_score INTEGER NOT NULL,
    score_breakdown_json TEXT,
    legal_category TEXT NOT NULL, -- GREEN, YELLOW, RED
    legal_review_status TEXT NOT NULL, -- Approved, Pending Review, Rejected
    opt_out_status INTEGER DEFAULT 0, -- 0 = No, 1 = Yes (Opt-out)
    outreach_status TEXT DEFAULT 'Not Contacted',
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_leads_score ON leads(partnership_intent_score);
CREATE INDEX IF NOT EXISTS idx_leads_category ON leads(legal_category);
CREATE INDEX IF NOT EXISTS idx_leads_email ON leads(business_email);
CREATE INDEX IF NOT EXISTS idx_leads_opt_out ON leads(opt_out_status);

-- Table for tracking opt-out requests
CREATE TABLE IF NOT EXISTS opt_out_registry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT UNIQUE NOT NULL,
    domain TEXT,
    opt_out_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    reason TEXT
);

-- Table for lawyer audit / sample review
CREATE TABLE IF NOT EXISTS legal_audit_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER,
    reviewed_by TEXT NOT NULL,
    review_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    verdict TEXT NOT NULL, -- Approved, Rejected, Conditional
    conditions TEXT,
    FOREIGN KEY(lead_id) REFERENCES leads(id)
);
