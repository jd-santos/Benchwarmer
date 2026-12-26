<script lang="ts">
	import { resolve } from '$app/paths';
	import type { ResolvedPathname } from '$app/types';
	import type { ConversationSummary, SearchHit } from '$lib/api/types';
	import {
		captureGaps,
		conversationLabel,
		formatTimestamp,
		hasMessageGap,
		highlightParts,
		plural
	} from '$lib/conversations/format';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const listHref = resolve('/conversations');

	function conversationHref(
		summary: ConversationSummary,
		hit: SearchHit | null = null
	): ResolvedPathname {
		const base = resolve('/conversations/[id]', { id: summary.id });
		const query = data.filters.q ? `?${new URLSearchParams({ q: data.filters.q })}` : '';
		const anchor = hit?.event_id ? `#${encodeURIComponent(hit.event_id)}` : '';
		return `${base}${query}${anchor}` as ResolvedPathname;
	}

	function pageHref(offset: number): ResolvedPathname {
		// eslint-disable-next-line svelte/prefer-svelte-reactivity -- built per call, never stored
		const params = new URLSearchParams();
		const { q, sourceId, activeSince, sort, group } = data.filters;
		if (q) params.set('q', q);
		if (sourceId) params.set('source', sourceId);
		if (activeSince) params.set('active_since', activeSince);
		if (sort !== 'activity_desc') params.set('sort', sort);
		if (group !== 'none') params.set('group', group);
		if (offset > 0) params.set('offset', String(offset));
		const search = params.toString();
		return `${listHref}${search ? `?${search}` : ''}` as ResolvedPathname;
	}

	function rowGroups(items: ConversationSummary[]) {
		if (data.filters.group === 'none') return [{ id: '', label: '', items }];
		// The API orders the full result by source before paginating. This only
		// renders the visible portion of those groups, without reordering rows.
		const groups: { id: string; label: string; items: ConversationSummary[] }[] = [];
		for (const item of items) {
			const last = groups[groups.length - 1];
			if (last?.id === item.source.id) last.items.push(item);
			else groups.push({ id: item.source.id, label: item.source.display_name, items: [item] });
		}
		return groups;
	}

	function sortDirection(column: 'activity' | 'messages'): 'ascending' | 'descending' | undefined {
		if (data.filters.group !== 'none' || !data.filters.sort.startsWith(`${column}_`)) {
			return undefined;
		}
		return data.filters.sort.endsWith('_asc') ? 'ascending' : 'descending';
	}

	function hitLabel(hit: SearchHit): string {
		const labels: Record<string, string> = {
			title: 'Title',
			text: 'Message',
			reasoning: 'Reasoning',
			tool_call: 'Tool call',
			tool_result: 'Tool output'
		};
		return labels[hit.field] ?? hit.field;
	}
</script>

{#snippet conversationCell(summary: ConversationSummary)}
	{@const gaps = captureGaps(summary.coverage)}
	<a class="conversation-row__title" href={conversationHref(summary)}>
		{conversationLabel(summary)}
	</a>
	<p class="conversation-row__meta conversation-table__compact">
		<span><span class="visually-hidden">Source: </span>{summary.source.display_name}</span>
		<span>{plural(summary.message_count, 'message')}</span>
	</p>
	{#if summary.branch_count > 1 || summary.relationship_counts.continuation || hasMessageGap(summary.coverage)}
		<p class="conversation-row__meta">
			{#if summary.branch_count > 1}
				<span>{plural(summary.branch_count, 'branch', 'branches')}</span>
			{/if}
			{#if summary.relationship_counts.continuation}
				<span>Continues another session</span>
			{/if}
			{#if hasMessageGap(summary.coverage)}
				<span class="capture-flag">Messages {summary.coverage.messages}</span>
			{/if}
		</p>
	{/if}
	{#if gaps.length > 0 && !hasMessageGap(summary.coverage)}
		<p class="conversation-row__capture">
			Capture: {gaps.map((gap) => `${gap.label} ${gap.state}`).join(', ')}
		</p>
	{/if}
	{#if summary.matches.length > 0}
		<ul class="search-hits" aria-label="Matches in {conversationLabel(summary)}">
			{#each summary.matches as hit, index (index)}
				<li>
					<span class="search-hits__field">{hitLabel(hit)}</span>
					<a href={conversationHref(summary, hit)}>
						{#each highlightParts(hit.snippet, data.filters.q) as part, partIndex (partIndex)}
							{#if part.match}<mark>{part.text}</mark>{:else}{part.text}{/if}
						{/each}
					</a>
				</li>
			{/each}
		</ul>
		{#if summary.match_count > summary.matches.length}
			<p class="search-hits__more">
				{plural(summary.match_count - summary.matches.length, 'more match', 'more matches')}
				in this conversation
			</p>
		{/if}
	{/if}
{/snippet}

<svelte:head>
	<title>Conversations · Benchwarmer</title>
	<meta name="description" content="Browse and search imported conversations." />
</svelte:head>

<!-- Load private transcripts and search results on navigation, not on hover. -->
<div class="conversations-page" data-sveltekit-preload-data="off">
	<header class="conversations-page__header">
		<h1>Conversations</h1>
	</header>

	{#key data.filters}
		<form class="conversation-search" method="GET" action={listHref} role="search">
			<div class="conversation-search__field conversation-search__query">
				<label for="conversation-query">Search text</label>
				<input
					id="conversation-query"
					name="q"
					type="search"
					value={data.filters.q}
					autocomplete="off"
					maxlength="500"
				/>
			</div>
			{#await data.sources}
				{#if data.filters.sourceId}
					<input type="hidden" name="source" value={data.filters.sourceId} />
				{/if}
			{:then sources}
				{#if sources?.items.length || data.filters.sourceId}
					<div class="conversation-search__field">
						<label for="conversation-source">Source</label>
						<select id="conversation-source" name="source" value={data.filters.sourceId}>
							<option value="">All sources</option>
							{#if data.filters.sourceId && !sources?.items.some((source) => source.id === data.filters.sourceId)}
								<option value={data.filters.sourceId}>Selected source (not listed)</option>
							{/if}
							{#each sources?.items ?? [] as source (source.id)}
								<option value={source.id}>{source.display_name}</option>
							{/each}
						</select>
					</div>
				{/if}
			{/await}
			<div class="conversation-search__field">
				<label for="conversation-since">Active since (UTC)</label>
				<input
					id="conversation-since"
					name="active_since"
					type="date"
					value={data.filters.activeSince}
					max="9999-12-31"
				/>
			</div>
			<div class="conversation-search__field">
				<label for="conversation-sort">Sort by</label>
				<select id="conversation-sort" name="sort" value={data.filters.sort}>
					<option value="activity_desc">Newest activity</option>
					<option value="activity_asc">Oldest activity</option>
					<option value="messages_desc">Most messages</option>
					<option value="messages_asc">Fewest messages</option>
				</select>
			</div>
			<div class="conversation-search__field">
				<label for="conversation-group">Group by</label>
				<select id="conversation-group" name="group" value={data.filters.group}>
					<option value="none">No grouping</option>
					<option value="source">Source</option>
				</select>
			</div>
			<button class="button button--primary" type="submit">Apply</button>
			{#if data.filters.q || data.filters.sourceId || data.filters.activeSince || data.filters.sort !== 'activity_desc' || data.filters.group !== 'none'}
				<a class="text-link" href={listHref}>Reset</a>
			{/if}
		</form>
	{/key}

	{#await data.conversations}
		<section class="status-panel status-panel--loading" aria-live="polite" aria-busy="true">
			<h2>Loading conversations</h2>
			<p>Reading the library…</p>
		</section>
	{:then page}
		{@const filtered = data.filters.q || data.filters.sourceId || data.filters.activeSince}
		{#if page.total === 0}
			<section class="status-panel" aria-labelledby="no-conversations-heading">
				{#if filtered}
					<h2 id="no-conversations-heading">No matching conversations</h2>
					<p>Try changing the search text or filters.</p>
				{:else}
					<h2 id="no-conversations-heading">No conversations imported</h2>
					<p>Import a source to start browsing.</p>
				{/if}
			</section>
		{:else if page.items.length === 0}
			<section class="status-panel" aria-labelledby="unavailable-page-heading">
				<h2 id="unavailable-page-heading">Page out of range</h2>
				<p><a href={pageHref(0)}>Go to the first page</a></p>
			</section>
		{:else}
			<p class="result-count" aria-live="polite">
				{#if data.filters.q}
					{plural(page.total, 'conversation')}
					{page.total === 1 ? 'matches' : 'match'} “{data.filters.q}”
				{:else}
					{plural(page.total, 'conversation')}
				{/if}
			</p>

			<table class="conversation-table">
				<caption class="visually-hidden">
					{data.filters.group === 'source' ? 'Conversations grouped by source' : 'Conversations'}
				</caption>
				<thead>
					<tr>
						<th scope="col">Conversation</th>
						<th scope="col" class="conversation-table__wide">Source</th>
						<th scope="col" aria-sort={sortDirection('activity')}>Last activity</th>
						<th
							scope="col"
							class="conversation-table__wide conversation-table__number"
							aria-sort={sortDirection('messages')}>Messages</th
						>
					</tr>
				</thead>
				{#each rowGroups(page.items) as group (group.id)}
					<tbody>
						{#if data.filters.group === 'source'}
							<tr><th scope="rowgroup" colspan="4">{group.label}</th></tr>
						{/if}
						{#each group.items as summary (summary.id)}
							<tr>
								<td>
									{@render conversationCell(summary)}
								</td>
								<td class="conversation-table__wide">{summary.source.display_name}</td>
								<td>
									{#if summary.last_activity_at}
										<time datetime={summary.last_activity_at}
											>{formatTimestamp(summary.last_activity_at)}</time
										>
									{:else}
										Not captured
									{/if}
								</td>
								<td class="conversation-table__wide conversation-table__number"
									>{summary.message_count}</td
								>
							</tr>
						{/each}
					</tbody>
				{/each}
			</table>

			{#if page.offset > 0 || page.total > page.limit}
				<nav class="pagination" aria-label="Conversation pages">
					{#if page.offset > 0}
						<a href={pageHref(Math.max(0, page.offset - page.limit))}>Previous</a>
					{/if}
					<span>
						{page.offset + 1}–{Math.min(page.offset + page.items.length, page.total)} of {page.total}
					</span>
					{#if page.offset + page.limit < page.total}
						<a href={pageHref(page.offset + page.limit)}>Next</a>
					{/if}
				</nav>
			{/if}
		{/if}
	{:catch}
		<section class="status-panel status-panel--error" role="alert">
			<h2>Conversations unavailable</h2>
			<p>
				The local API could not provide the library. Check that it is running and reload this page.
			</p>
		</section>
	{/await}
</div>
