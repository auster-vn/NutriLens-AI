-- Application startup imports historical confirmations into the review queue.

CREATE TABLE IF NOT EXISTS product_versions (
	id VARCHAR(64) NOT NULL,
	barcode VARCHAR(32) NOT NULL,
	payload JSON NOT NULL,
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_product_versions_barcode ON product_versions (barcode);

CREATE TABLE IF NOT EXISTS label_proposals (
	id VARCHAR(36) NOT NULL,
	barcode VARCHAR(32) NOT NULL,
	owner_key VARCHAR(80) NOT NULL,
	base_version VARCHAR(64),
	payload JSON NOT NULL,
	status VARCHAR(24) NOT NULL,
	reason TEXT,
	reviewed_at TIMESTAMP WITHOUT TIME ZONE,
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(id) REFERENCES product_label_extractions (id)
);

CREATE INDEX IF NOT EXISTS ix_label_proposals_barcode ON label_proposals (barcode);

CREATE INDEX IF NOT EXISTS ix_label_proposals_owner_key ON label_proposals (owner_key);

CREATE INDEX IF NOT EXISTS ix_label_proposals_status ON label_proposals (status);

CREATE TABLE IF NOT EXISTS label_jobs (
	id VARCHAR(36) NOT NULL,
	owner VARCHAR(96) NOT NULL,
	user_id VARCHAR(36),
	barcode VARCHAR(32) NOT NULL,
	mime VARCHAR(32) NOT NULL,
	image BYTEA,
	status VARCHAR(16) NOT NULL,
	attempts INTEGER NOT NULL,
	lease_until TIMESTAMP WITHOUT TIME ZONE,
	result_id VARCHAR(36),
	error VARCHAR(512),
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(result_id) REFERENCES product_label_extractions (id)
);

CREATE INDEX IF NOT EXISTS ix_label_jobs_owner ON label_jobs (owner);

CREATE INDEX IF NOT EXISTS ix_label_jobs_status ON label_jobs (status);

CREATE TABLE IF NOT EXISTS scan_outcomes (
	id SERIAL NOT NULL,
	outcome VARCHAR(24) NOT NULL,
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_scan_outcomes_created_at ON scan_outcomes (created_at);
