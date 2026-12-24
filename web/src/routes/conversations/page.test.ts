// @vitest-environment jsdom

import { cleanup, render } from '@testing-library/svelte';
import { afterEach, describe, expect, it } from 'vitest';
import type { ConversationsResponse } from '$lib/api/types';
import { summary } from '$lib/conversations/fixtures';
import Page from './+page.svelte';
import { _filtersFrom, type ConversationFilters } from './+page';

const noFilters = _filtersFrom(new URLSearchParams());

function renderPage(
	conversations: Promise<ConversationsResponse>,
	filters: ConversationFilters = noFilters
) {
	return render(Page, {
		props: {
			data: { filters, conversations, sources: Promise.resolve(null) },
			params: {}
		}
	});
}

afterEach(cleanup);

describe('conversation table', () => {
	it('uses native table semantics and shows captured metadata', async () => {
		const { findByRole, getByRole, getByText } = renderPage(
			Promise.resolve({ items: [summary], total: 1, limit: 50, offset: 0 })
		);

		expect(await findByRole('table', { name: 'Conversations' })).toBeTruthy();
		expect(getByRole('link', { name: 'Refund investigation' })).toBeTruthy();
		expect(getByRole('columnheader', { name: 'Last activity' }).getAttribute('aria-sort')).toBe(
			'descending'
		);
		expect(getByText('1 conversation')).toBeTruthy();
		expect(getByText('Mar 1, 2026, 11:18 AM UTC')).toBeTruthy();
		expect(getByText('2 branches')).toBeTruthy();
		expect(getByText('Capture: usage unknown')).toBeTruthy();
	});

	it('shows anchored, highlighted search matches', async () => {
		const hit = {
			event_id: 'e1',
			block_id: 'e1:b0',
			field: 'text',
			snippet: 'I need a refund for the second item.'
		};
		const { findByRole, container, getByText } = renderPage(
			Promise.resolve({
				items: [{ ...summary, match_count: 3, matches: [hit] }],
				total: 1,
				limit: 50,
				offset: 0
			}),
			{ ...noFilters, q: 'refund' }
		);

		const matches = await findByRole('list', { name: 'Matches in Refund investigation' });
		expect(matches.querySelector('a')?.getAttribute('href')).toBe(
			'/conversations/conversation-a?q=refund#e1'
		);
		expect(container.querySelector('mark')?.textContent).toBe('refund');
		expect(getByText('2 more matches in this conversation')).toBeTruthy();
	});

	it('distinguishes an empty library from a search with no matches', async () => {
		const empty = { items: [], total: 0, limit: 50, offset: 0 };
		const library = renderPage(Promise.resolve(empty));
		expect(await library.findByRole('heading', { name: 'No conversations imported' })).toBeTruthy();
		cleanup();

		const search = renderPage(Promise.resolve(empty), { ...noFilters, q: 'missing' });
		expect(await search.findByRole('heading', { name: 'No matching conversations' })).toBeTruthy();
	});

	it('renders source sections in API order and preserves URL state across pages', async () => {
		const filters = _filtersFrom(
			new URLSearchParams(
				'q=refund&source=custom&active_since=2026-02-01&sort=messages_asc&group=source'
			)
		);
		const { findByRole, getByRole } = renderPage(
			Promise.resolve({ items: [summary], total: 80, limit: 50, offset: 0 }),
			filters
		);
		const table = await findByRole('table', { name: 'Conversations grouped by source' });
		expect(table.querySelector('tbody th[scope="rowgroup"]')?.textContent).toBe(
			summary.source.display_name
		);
		const next = getByRole('link', { name: 'Next' }).getAttribute('href');
		expect(_filtersFrom(new URL(next!, 'http://example.test').searchParams)).toEqual({
			...filters,
			offset: 50
		});
	});

	it('recovers from a stale page offset without dropping filters', async () => {
		const { findByRole, getByRole } = renderPage(
			Promise.resolve({ items: [], total: 1, limit: 50, offset: 100 }),
			{ ...noFilters, q: 'refund', offset: 100 }
		);
		expect(await findByRole('heading', { name: 'Page out of range' })).toBeTruthy();
		expect(getByRole('link', { name: 'Go to the first page' }).getAttribute('href')).toBe(
			'/conversations?q=refund'
		);
	});

	it('normalizes unsupported URL controls before calling the API', () => {
		expect(
			_filtersFrom(
				new URLSearchParams('sort=title&group=project&active_since=2026-02-30&offset=1x')
			)
		).toEqual(noFilters);
	});

	it('shows a recovery path when the API fails', async () => {
		const request = Promise.reject(new Error('offline'));
		request.catch(() => undefined);
		const { findByRole, getByText } = renderPage(request);

		expect(await findByRole('alert')).toBeTruthy();
		expect(getByText('Conversations unavailable')).toBeTruthy();
	});
});
