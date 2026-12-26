/**
 * Typed client for Benchwarmer's `/api/v1`.
 *
 * The harness reaches library data only through this API. Python stays
 * authoritative for conversation contracts, evidence resolution, and bundle
 * revisions; nothing here opens the SQLite database.
 */

export type CoverageState = 'available' | 'partial' | 'unavailable' | 'unknown' | 'redacted';
export type EventKind = 'message' | 'compaction' | 'configuration' | 'unknown';
export type EventRole = 'system' | 'developer' | 'user' | 'assistant' | 'tool' | 'unknown';
export type BlockKind = 'text' | 'reasoning' | 'tool_call' | 'tool_result' | 'attachment' | 'unknown';

export interface SourceRef {
	id: string;
	kind: string;
	display_name: string;
}

export interface TopicSuggestion {
	topic_id: string;
	label: string;
	rules_version: number;
	matched_alias: string;
	field: 'title' | 'user_text';
	event_id: string | null;
	block_id: string | null;
}

export interface ConversationSummary {
	id: string;
	source: SourceRef;
	native_id: string;
	revision: string;
	captured_at: string;
	title: string | null;
	preview: string | null;
	started_at: string | null;
	last_activity_at: string | null;
	event_count: number;
	message_count: number;
	observed_user_turn_count: number;
	topic_suggestions: TopicSuggestion[] | null;
	branch_count: number;
	relationship_counts: Record<string, number>;
	coverage: Record<string, CoverageState>;
	match_count: number;
}

export interface ConversationsPage {
	items: ConversationSummary[];
	total: number;
	limit: number;
	offset: number;
}

export interface ContentBlock {
	id: string;
	kind: BlockKind;
	text: string | null;
	tool_call_id: string | null;
	artifact_id: string | null;
	extensions: Record<string, unknown>;
}

export interface ConversationEvent {
	id: string;
	native_id: string;
	ordinal: number;
	parent_id: string | null;
	kind: EventKind;
	role: EventRole;
	occurred_at: string | null;
	content: ContentBlock[];
	extensions: Record<string, unknown>;
}

export interface Branch {
	id: string;
	leaf_event_id: string;
	event_ids: string[];
	fork_event_id: string | null;
	divergent_event_id: string | null;
	is_original: boolean;
	models: string[];
}

export interface ConversationDetail {
	summary: ConversationSummary;
	is_latest: boolean;
	revisions: { revision: string; captured_at: string }[];
	events: ConversationEvent[];
	branches: Branch[];
}

/** Mirrors `benchwarmer.outline.ConversationOutline`. */
export interface Heading {
	id: string;
	block_id: string;
	level: number;
	label: string;
	text_start: number;
	text_end: number;
}

export interface ToolActivity {
	block_id: string;
	kind: 'tool_call' | 'tool_result';
	tool_call_id: string;
	tool_name: string | null;
	chars: number | null;
}

export interface OutlineEvent {
	id: string;
	native_id: string;
	ordinal: number;
	parent_id: string | null;
	kind: EventKind;
	role: EventRole;
	occurred_at: string | null;
	boundary: 'compaction' | 'configuration' | null;
	text_chars: number;
	reasoning_chars: number;
	text_captured: boolean;
	block_counts: Partial<Record<BlockKind, number>>;
	tools: ToolActivity[];
	headings: Heading[];
	preview: string | null;
}

export interface Exchange {
	id: string;
	user_event_id: string | null;
	event_ids: string[];
	assistant_event_count: number;
	tool_call_count: number;
	assistant_text_chars: number;
	heading_count: number;
}

export interface Segment {
	id: string;
	event_ids: string[];
	opened_by: 'start' | 'compaction' | 'configuration';
	closed_by: 'end' | 'compaction' | 'configuration';
}

export interface PathOutline {
	id: string;
	leaf_event_id: string;
	is_original: boolean;
	fork_event_id: string | null;
	divergent_event_id: string | null;
	event_ids: string[];
	exchanges: Exchange[];
	segments: Segment[];
}

export interface ConversationOutline {
	schema_version: 1;
	producer: string;
	producer_version: string;
	conversation_id: string;
	revision: string;
	event_count: number;
	coverage: Record<string, string>;
	events: OutlineEvent[];
	paths: PathOutline[];
	notes: string[];
}

export type EvidenceRole = 'requirement' | 'action' | 'result' | 'correction' | 'context';
export type BundleStatus = 'draft' | 'reviewed' | 'analysis_only' | 'rejected';
export type BundleOrigin = 'human' | 'generated';

export interface EvidenceRef {
	conversation_id: string;
	revision: string;
	event_id: string;
	block_id?: string | null;
	text_start?: number | null;
	text_end?: number | null;
}

export interface BundleItem {
	ref: EvidenceRef;
	role: EvidenceRole;
	note?: string | null;
}

/** The closed vocabulary of work types; mirrors `ObjectiveType` in Python. */
export const OBJECTIVE_TYPES = [
	'bug',
	'feature',
	'refactor',
	'test',
	'performance',
	'infrastructure',
	'analytics',
	'research',
	'design',
	'writing',
	'review',
	'unknown'
] as const;
export type ObjectiveType = (typeof OBJECTIVE_TYPES)[number];

export interface BundleDocument {
	schema_version?: 3;
	/** What the bundle represents, in a sentence or two for a human reader. */
	summary?: string;
	/** The kind of work in general terms; bundles are grouped on it. */
	objective?: string;
	/** The closed category of that work; the first grouping level above the objective. */
	objective_type?: ObjectiveType;
	/** What this particular piece of work tried to achieve. */
	goal?: string;
	status?: BundleStatus;
	items: BundleItem[];
	rationale?: string | null;
	missing_evidence?: string[];
}

export interface BundleIssue {
	item_index: number | null;
	code: string;
	message: string;
}

/** Which harness run and model produced a generated revision; mirrors `RunProvenance` in Python. */
export interface RunProvenance {
	run_id: string;
	workflow: string;
	harness_version: string;
	provider: string;
	model: string;
	thinking_level: string | null;
	report_path: string | null;
}

export interface BundleSummary {
	id: string;
	revision: number;
	summary: string;
	objective: string;
	objective_type: ObjectiveType;
	goal: string;
	status: BundleStatus;
	origin: BundleOrigin;
	producer: string;
	run_id: string | null;
	item_count: number;
	conversation_ids: string[];
	updated_at: string;
}

export interface BundleDetail {
	id: string;
	revision: number;
	latest_revision: number;
	origin: BundleOrigin;
	producer: string;
	provenance: RunProvenance | null;
	request_id: string | null;
	document: Required<Pick<BundleDocument, 'items'>> & BundleDocument;
}

export type CreateBundleResult =
	| { ok: true; bundle: BundleDetail; existing: boolean }
	| { ok: false; issues: BundleIssue[] };

/** Mirrors `benchwarmer.runs`: raw usage and the catalog estimate for one model or tool. */
export interface RunModelUsage {
	input: number;
	output: number;
	cache_read: number;
	cache_write: number;
	total_tokens: number;
	cost: { input: number; output: number; cache_read: number; cache_write: number; total: number };
}

export interface RunUsageTotal {
	models: Record<string, RunModelUsage>;
	tools: Record<string, RunModelUsage>;
}

export interface RunInput {
	id: string;
	kind: 'conversation' | 'session';
	status: 'done' | 'unanswered' | 'error';
	reason?: string | null;
	bundle_ids?: string[];
	usage: RunUsageTotal;
}

/** The record a workflow sends the application when it finishes; mirrors `HarnessRunRecord`. */
export interface HarnessRunRecord {
	run_id: string;
	workflow: string;
	harness_version: string;
	started_at: string;
	finished_at: string;
	api_base_url: string;
	model: { provider: string; model_id: string; thinking_level: string | null; base_url_override: string | null };
	producer: string;
	inputs: RunInput[];
	usage_total: RunUsageTotal;
	pricing_source: string;
	report_path: string | null;
}

/** Mirrors `benchwarmer.anonymize`: fixture-file shapes and check results. */
export interface FixtureBlock {
	kind: BlockKind;
	text: string | null;
	tool_call_id: string | null;
	artifact_id: string | null;
	extensions: Record<string, unknown>;
}

export interface FixtureEvent {
	native_id: string;
	ordinal: number;
	parent_id: string | null;
	kind: EventKind;
	role: EventRole;
	occurred_at: string | null;
	content: FixtureBlock[];
	extensions: Record<string, unknown>;
}

export interface FixtureConversation {
	native_id: string;
	title: string | null;
	coverage: Record<string, string> | null;
	usage: Record<string, unknown>[];
	events: FixtureEvent[];
	relationships: Record<string, unknown>[];
}

export type ScrubCategory = 'term' | 'email' | 'url' | 'path' | 'ipv6' | 'ipv4' | 'secret' | 'hostname';

export interface ScrubSpan {
	event_id: string | null;
	block_id: string | null;
	category: ScrubCategory;
	text_start: number;
	text_end: number;
	placeholder: string;
}

export interface ScrubReport {
	schema_version: 1;
	producer: string;
	producer_version: string;
	native_id: string;
	source_version: string | null;
	term_count: number;
	counts: Partial<Record<ScrubCategory, number>>;
	placeholders: Record<string, ScrubCategory>;
	spans: ScrubSpan[];
	notes: string[];
}

export interface ScrubbedSession {
	native_id: string;
	source_version: string | null;
	title: string | null;
	events: ConversationEvent[];
	fixture: FixtureConversation;
	report: ScrubReport;
}

export interface FidelityIssue {
	code: string;
	ordinal: number | null;
	message: string;
}

export interface LeakIssue {
	code: 'term' | 'original_span';
	location: string;
	text_start: number;
	text_end: number;
	category: ScrubCategory | null;
}

export interface FixtureCheck {
	schema_version: 1;
	producer: string;
	producer_version: string;
	native_id: string;
	fidelity: FidelityIssue[];
	leaks: LeakIssue[];
	ok: boolean;
}

export class BenchwarmerApiError extends Error {
	constructor(
		readonly status: number,
		readonly method: string,
		readonly path: string,
		readonly body: string
	) {
		super(`${method} ${path} failed with ${status}: ${body.slice(0, 500)}`);
		this.name = 'BenchwarmerApiError';
	}
}

export interface ListConversationsParams {
	q?: string;
	source_kind?: string;
	include_topics?: boolean;
	limit?: number;
	offset?: number;
}

export class BenchwarmerClient {
	private readonly base: string;

	constructor(
		baseUrl: string,
		private readonly fetchImpl: typeof fetch = fetch
	) {
		this.base = baseUrl.replace(/\/+$/, '') + '/api/v1';
	}

	async listConversations(params: ListConversationsParams = {}): Promise<ConversationsPage> {
		const search = new URLSearchParams();
		for (const [key, value] of Object.entries(params)) {
			if (value !== undefined) search.set(key, String(value));
		}
		const query = search.size ? `?${search}` : '';
		return this.json<ConversationsPage>('GET', `/conversations${query}`);
	}

	async getConversation(id: string, revision?: string): Promise<ConversationDetail> {
		const query = revision ? `?revision=${encodeURIComponent(revision)}` : '';
		return this.json<ConversationDetail>('GET', `/conversations/${encodeURIComponent(id)}${query}`);
	}

	async getOutline(id: string, revision?: string): Promise<ConversationOutline> {
		const query = revision ? `?revision=${encodeURIComponent(revision)}` : '';
		return this.json<ConversationOutline>(
			'GET',
			`/conversations/${encodeURIComponent(id)}/outline${query}`
		);
	}

	async listBundles(conversationId?: string): Promise<BundleSummary[]> {
		const query = conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : '';
		const page = await this.json<{ items: BundleSummary[] }>('GET', `/bundles${query}`);
		return page.items;
	}

	/**
	 * Create a bundle; evidence that does not resolve comes back as issues, not an exception.
	 *
	 * With a `requestId`, repeating the call returns the bundle it already
	 * created (`existing: true`) instead of a second one.
	 */
	async createBundle(
		document: BundleDocument,
		origin: BundleOrigin,
		producer: string,
		options: { provenance?: RunProvenance; requestId?: string } = {}
	): Promise<CreateBundleResult> {
		const response = await this.request('POST', '/bundles', {
			document,
			origin,
			producer,
			...(options.provenance ? { provenance: options.provenance } : {}),
			...(options.requestId ? { request_id: options.requestId } : {})
		});
		if (response.status === 422) {
			const body = (await response.json()) as { issues?: BundleIssue[]; detail?: unknown };
			if (Array.isArray(body.issues)) return { ok: false, issues: body.issues };
			return {
				ok: false,
				issues: [{ item_index: null, code: 'invalid_request', message: JSON.stringify(body.detail) }]
			};
		}
		if (!response.ok) {
			throw new BenchwarmerApiError(response.status, 'POST', '/bundles', await response.text());
		}
		return { ok: true, existing: response.status === 200, bundle: (await response.json()) as BundleDetail };
	}

	async getBundle(id: string): Promise<BundleDetail> {
		return this.json<BundleDetail>('GET', `/bundles/${encodeURIComponent(id)}`);
	}

	/**
	 * Save a new revision of a bundle. `baseRevision` must be the revision the
	 * caller read; the API answers 409 when the bundle changed meanwhile.
	 */
	async updateBundle(
		id: string,
		document: BundleDocument,
		baseRevision: number,
		origin: BundleOrigin,
		producer: string,
		options: { provenance?: RunProvenance } = {}
	): Promise<BundleDetail> {
		return this.json<BundleDetail>('PUT', `/bundles/${encodeURIComponent(id)}`, {
			document,
			base_revision: baseRevision,
			origin,
			producer,
			...(options.provenance ? { provenance: options.provenance } : {})
		});
	}

	/** Record a finished run; sending the same run id again replaces the earlier record. */
	async recordRun(record: HarnessRunRecord): Promise<HarnessRunRecord> {
		return this.json<HarnessRunRecord>('PUT', `/runs/${encodeURIComponent(record.run_id)}`, record);
	}

	/** Scrub raw Pi session content in memory; the API stores nothing. */
	async scrubPiSession(content: string, terms: string[]): Promise<ScrubbedSession> {
		return this.json<ScrubbedSession>('POST', '/fixtures/scrub-pi-session', { content, terms });
	}

	/** Structural fidelity and leak findings for a candidate against raw session content. */
	async checkFixture(content: string, candidate: FixtureConversation, terms: string[]): Promise<FixtureCheck> {
		return this.json<FixtureCheck>('POST', '/fixtures/check', { content, candidate, terms });
	}

	private async request(method: string, path: string, body?: unknown): Promise<Response> {
		const init: RequestInit = { method, headers: { accept: 'application/json' } };
		if (body !== undefined) {
			init.headers = { ...init.headers, 'content-type': 'application/json' };
			init.body = JSON.stringify(body);
		}
		return this.fetchImpl(this.base + path, init);
	}

	private async json<T>(method: string, path: string, body?: unknown): Promise<T> {
		const response = await this.request(method, path, body);
		if (!response.ok) {
			throw new BenchwarmerApiError(response.status, method, path, await response.text());
		}
		return (await response.json()) as T;
	}
}
