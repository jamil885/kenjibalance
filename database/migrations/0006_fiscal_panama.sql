-- Ledgeria Phase 6: Fiscal Panama. Rules are versioned data with source metadata.
CREATE TABLE fiscal_profiles(
 id TEXT PRIMARY KEY NOT NULL, organization_id TEXT NOT NULL UNIQUE,
 taxpayer_type TEXT NOT NULL CHECK(taxpayer_type IN('natural_person','legal_entity')),
 ruc TEXT, itbms_applicable INTEGER NOT NULL DEFAULT 0 CHECK(itbms_applicable IN(0,1)),
 itbms_frequency TEXT NOT NULL DEFAULT 'none' CHECK(itbms_frequency IN('none','monthly','quarterly')),
 fiscal_year_end TEXT NOT NULL DEFAULT '12-31' CHECK(fiscal_year_end GLOB '[0-1][0-9]-[0-3][0-9]'),
 rule_set_version TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 updated_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 FOREIGN KEY(organization_id) REFERENCES organizations(id) ON DELETE RESTRICT,
 CHECK((itbms_applicable=0 AND itbms_frequency='none') OR (itbms_applicable=1 AND itbms_frequency IN('monthly','quarterly')))
);
CREATE TABLE fiscal_rule_sets(
 id TEXT PRIMARY KEY NOT NULL, jurisdiction TEXT NOT NULL, tax_year INTEGER NOT NULL,
 version TEXT NOT NULL, effective_from TEXT, effective_to TEXT, source_metadata_json TEXT NOT NULL,
 rules_json TEXT NOT NULL, installed_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 UNIQUE(jurisdiction,tax_year,version)
);
CREATE TABLE tax_rules(
 id TEXT PRIMARY KEY NOT NULL, rule_set_id TEXT NOT NULL, rule_key TEXT NOT NULL, tax_type TEXT NOT NULL,
 rule_json TEXT NOT NULL, source_id TEXT NOT NULL, UNIQUE(rule_set_id,rule_key),
 FOREIGN KEY(rule_set_id) REFERENCES fiscal_rule_sets(id) ON DELETE RESTRICT
);
CREATE TABLE tax_account_mappings(
 id TEXT PRIMARY KEY NOT NULL, organization_id TEXT NOT NULL, account_id TEXT NOT NULL, tax_year INTEGER NOT NULL,
 category TEXT NOT NULL CHECK(category IN('taxable_income','deductible_cost','deductible_expense','deduction','non_deductible','itbms_output','itbms_input','itbms_withheld')),
 notes TEXT, UNIQUE(organization_id,account_id,tax_year,category),
 FOREIGN KEY(organization_id,account_id) REFERENCES accounts(organization_id,id) ON DELETE RESTRICT
);
CREATE INDEX tax_mapping_org_year_idx ON tax_account_mappings(organization_id,tax_year,category);
CREATE TABLE tax_periods(
 id TEXT PRIMARY KEY NOT NULL, organization_id TEXT NOT NULL, tax_type TEXT NOT NULL CHECK(tax_type IN('income_tax','itbms','withholding')),
 starts_on TEXT NOT NULL CHECK(date(starts_on)=starts_on), ends_on TEXT NOT NULL CHECK(date(ends_on)=ends_on AND ends_on>=starts_on), due_on TEXT CHECK(due_on IS NULL OR date(due_on)=due_on),
 status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN('draft','prepared','reviewed','filed','paid','not_applicable')),
 amount_minor INTEGER, rule_set_version TEXT NOT NULL, UNIQUE(organization_id,tax_type,starts_on,ends_on),
 FOREIGN KEY(organization_id) REFERENCES organizations(id) ON DELETE RESTRICT
);
CREATE TABLE tax_declarations(
 id TEXT PRIMARY KEY NOT NULL, organization_id TEXT NOT NULL, tax_period_id TEXT NOT NULL, form_code TEXT NOT NULL,
 rule_set_version TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'prepared' CHECK(status IN('prepared','reviewed','exported')),
 totals_json TEXT NOT NULL, warnings_json TEXT NOT NULL DEFAULT '[]', prepared_by TEXT NOT NULL,
 prepared_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 UNIQUE(organization_id,id), UNIQUE(organization_id,tax_period_id),
 FOREIGN KEY(organization_id) REFERENCES organizations(id) ON DELETE RESTRICT,
 FOREIGN KEY(tax_period_id) REFERENCES tax_periods(id) ON DELETE RESTRICT,
 FOREIGN KEY(prepared_by) REFERENCES users(id) ON DELETE RESTRICT
);
CREATE TABLE tax_declaration_lines(
 id TEXT PRIMARY KEY NOT NULL, organization_id TEXT NOT NULL, declaration_id TEXT NOT NULL,
 label TEXT NOT NULL, amount_minor INTEGER NOT NULL, rule_key TEXT, source_account_ids_json TEXT NOT NULL DEFAULT '[]',
 FOREIGN KEY(organization_id,declaration_id) REFERENCES tax_declarations(organization_id,id) ON DELETE RESTRICT
);
CREATE INDEX tax_declaration_lines_decl_idx ON tax_declaration_lines(organization_id,declaration_id);


-- Built-in 2026 Panama rule-set metadata. Full source-linked pack remains in fiscal-rules/panama/2026/rules.json.
INSERT INTO fiscal_rule_sets(id,jurisdiction,tax_year,version,effective_from,effective_to,source_metadata_json,rules_json)
VALUES('frs_pa_2026_1','PA',2026,'2026.1','2026-01-01','2026-12-31',
'{"authority":"Dirección General de Ingresos","retrievedAt":"2026-10-05","pack":"fiscal-rules/panama/2026/rules.json"}',
'{"pack":"fiscal-rules/panama/2026/rules.json"}');
INSERT INTO tax_rules(id,rule_set_id,rule_key,tax_type,rule_json,source_id) VALUES
('tr_pa_isr_natural_2026','frs_pa_2026_1','pa.isr.natural.2026','income_tax','{"implementation":"rule-pack"}','dgi-income-rates'),
('tr_pa_isr_legal_2026','frs_pa_2026_1','pa.isr.legal.general.2026','income_tax','{"implementation":"rule-pack"}','dgi-income-rates'),
('tr_pa_itbms_2026','frs_pa_2026_1','pa.itbms.2026','itbms','{"implementation":"rule-pack"}','dgi-itbms');
