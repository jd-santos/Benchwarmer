import {
	getConversations,
	getSources,
	type ConversationGroup,
	type ConversationSort
} from '$lib/api/client';
import type { PageLoad } from './$types';

export const _PAGE_SIZE = 50;

export interface ConversationFilters {
	q: string;
	sourceId: string;
	activeSince: string;
	sort: ConversationSort;
	group: ConversationGroup;
	offset: number;
}

function activityDate(value: string): string {
	if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith('0000-')) return '';
	const timestamp = Date.parse(`${value}T00:00:00Z`);
	return Number.isFinite(timestamp) && new Date(timestamp).toISOString().startsWith(value)
		? value
		: '';
}

export function _filtersFrom(searchParams: URLSearchParams): ConversationFilters {
	const rawOffset = searchParams.get('offset') ?? '';
	const offset = /^\d+$/.test(rawOffset) ? Number(rawOffset) : 0;
	const sort = searchParams.get('sort');
	return {
		q: searchParams.get('q')?.trim() ?? '',
		sourceId: searchParams.get('source') ?? '',
		activeSince: activityDate(searchParams.get('active_since') ?? ''),
		sort:
			sort === 'activity_asc' || sort === 'messages_desc' || sort === 'messages_asc'
				? sort
				: 'activity_desc',
		group: searchParams.get('group') === 'source' ? 'source' : 'none',
		offset: Number.isSafeInteger(offset) ? offset : 0
	};
}

export const load: PageLoad = ({ fetch, url }) => {
	const filters = _filtersFrom(url.searchParams);
	return {
		filters,
		conversations: getConversations(
			{
				q: filters.q || undefined,
				sourceId: filters.sourceId || undefined,
				activeSince: filters.activeSince || undefined,
				sort: filters.sort,
				group: filters.group,
				limit: _PAGE_SIZE,
				offset: filters.offset
			},
			{ fetch }
		),
		// The filter is optional; a source-status failure must not hide the library.
		sources: getSources({ fetch }).catch(() => null)
	};
};
