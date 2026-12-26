import { access } from 'node:fs/promises';
import type { Page } from '@playwright/test';
import { expect, startFoundation, test } from './support/foundation';

test.use({ timezoneId: 'UTC' });

const hermesCoverage = {
	Sessions: 'Available',
	'Token usage': 'Partial',
	'Request IDs': 'Unavailable',
	'Actual charges': 'Unknown',
	'List-price estimates': 'Unavailable',
	'Subscription expense': 'Unknown',
	Quota: 'Unknown',
	Credits: 'Unknown',
	Prompts: 'Partial',
	Classifications: 'Unknown'
} as const;

async function expectNoHorizontalOverflow(page: Page): Promise<void> {
	const width = await page.evaluate(() => ({
		client: document.documentElement.clientWidth,
		scroll: document.documentElement.scrollWidth
	}));
	expect(width.scroll).toBeLessThanOrEqual(width.client);
}

async function expectFixtureSources(page: Page): Promise<void> {
	await expect(page.getByText('3 sources configured')).toBeVisible();
	const table = page.getByRole('table');
	await expect(table.getByRole('columnheader', { name: /Synthetic Codex profile/ })).toBeVisible();
	await expect(table.getByRole('columnheader', { name: /Synthetic Pi profile/ })).toBeVisible();
	const hermes = table.getByRole('columnheader', { name: /Synthetic Hermes profile/ });
	const column = await hermes.evaluate((header: HTMLTableCellElement) => header.cellIndex - 1);
	const hermesCell = (label: string) =>
		table
			.getByRole('row')
			.filter({ has: page.getByRole('rowheader', { name: label, exact: true }) })
			.getByRole('cell')
			.nth(column);
	await expect(hermesCell('Last import')).toContainText('Sep 16, 2026, 11:55 AM UTC');
	for (const [label, state] of Object.entries(hermesCoverage)) {
		await expect(hermesCell(label)).toContainText(state);
	}
}

test('completes the fixture-backed desktop flow', async ({ foundation, page }) => {
	await access(foundation.dataRoot);
	await page.setViewportSize({ width: 1280, height: 900 });

	const health = await page.request.get(`${foundation.apiUrl}/api/v1/health`);
	expect(health.ok()).toBe(true);
	const healthStatus = await health.json();
	expect(healthStatus).toMatchObject({ status: 'ok', data_root_writable: true });
	expect(healthStatus.alembic_revision).toMatch(/\S+/);

	await page.goto(foundation.webUrl);
	await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible();
	await expect(page.getByText('API online', { exact: true })).toBeVisible();
	await expect(page.getByText(`Database revision ${healthStatus.alembic_revision}`)).toBeVisible();
	const sources = page.getByRole('region', { name: 'Sources' });
	await expect(sources.getByRole('rowheader')).toHaveCount(3);
	await expect(sources.getByRole('cell', { name: 'Never imported' })).toHaveCount(2);
	await expectNoHorizontalOverflow(page);

	await sources.getByRole('link', { name: 'Coverage details' }).click();
	await expect(page).toHaveURL(`${foundation.webUrl}/sources`);
	await expect(page.getByRole('heading', { name: 'Sources', exact: true })).toBeVisible();
	await expectFixtureSources(page);
	await expectNoHorizontalOverflow(page);
});

test('completes the fixture-backed flow at 375px using only the keyboard', async ({
	foundation,
	page
}) => {
	await page.setViewportSize({ width: 375, height: 812 });
	await page.goto(foundation.webUrl);
	await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible();
	await expect(page.getByRole('region', { name: 'Sources' }).getByRole('rowheader')).toHaveCount(3);
	await expectNoHorizontalOverflow(page);

	await page.keyboard.press('Tab');
	await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused();
	await expect(page.getByRole('link', { name: 'Skip to content' })).toBeVisible();
	await page.keyboard.press('Tab');
	await expect(page.getByRole('link', { name: 'Benchwarmer' })).toBeFocused();
	await page.keyboard.press('Tab');
	const menu = page.getByRole('button', { name: 'Navigation' });
	await expect(menu).toBeFocused();
	await page.keyboard.press('Enter');
	await expect(menu).toHaveAttribute('aria-expanded', 'true');
	const navigation = page.getByRole('navigation', { name: 'Primary' });
	for (const name of ['Overview', 'Conversations', 'Bundles', 'Tasks', 'Runs', 'Sources']) {
		await page.keyboard.press('Tab');
		await expect(navigation.getByRole('link', { name, exact: true })).toBeFocused();
	}
	await page.keyboard.press('Enter');

	await expect(page).toHaveURL(`${foundation.webUrl}/sources`);
	await expect(menu).toHaveAttribute('aria-expanded', 'false');
	await expect(page.locator('[data-navigation-links]')).toBeHidden();
	await expect(page.getByRole('heading', { name: 'Sources', exact: true })).toBeVisible();
	await expectFixtureSources(page);
	await expectNoHorizontalOverflow(page);
});

test('shows an actionable state when API requests fail', async ({ foundation, page }) => {
	await page.route(`${foundation.webUrl}/api/**`, (route) => route.abort('connectionfailed'));

	await page.goto(foundation.webUrl);
	const alert = page.getByRole('alert');
	await expect(alert.getByRole('heading', { name: 'API unavailable' })).toBeVisible();
	await expect(alert).toContainText('Check that it is running and reload this page.');
	await expect(page.getByText('API online', { exact: true })).toHaveCount(0);
});

test('removes its temporary data root during teardown', async () => {
	const foundation = await startFoundation();
	const dataRoot = foundation.dataRoot;
	await access(dataRoot);

	await foundation.stop();

	await expect(access(dataRoot)).rejects.toMatchObject({ code: 'ENOENT' });
});

test('retains durable fixture state across a FastAPI restart', async ({ foundation, page }) => {
	const beforeHealth = await page.request.get(`${foundation.apiUrl}/api/v1/health`);
	const beforeSources = await page.request.get(`${foundation.apiUrl}/api/v1/sources`);
	expect(beforeHealth.ok()).toBe(true);
	expect(beforeSources.ok()).toBe(true);

	await foundation.restart();

	const afterHealth = await page.request.get(`${foundation.apiUrl}/api/v1/health`);
	const afterSources = await page.request.get(`${foundation.apiUrl}/api/v1/sources`);
	expect(afterHealth.ok()).toBe(true);
	expect(afterSources.ok()).toBe(true);
	expect(await afterHealth.json()).toEqual(await beforeHealth.json());
	expect(await afterSources.json()).toEqual(await beforeSources.json());

	await page.goto(foundation.webUrl);
	await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible();
	await expect(page.getByRole('region', { name: 'Sources' }).getByRole('rowheader')).toHaveCount(3);
});
