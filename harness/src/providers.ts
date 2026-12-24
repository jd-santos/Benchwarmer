/**
 * Model providers for harness workflows.
 *
 * The pi-ai catalog is registered within the operator's provider lists, and
 * each provider resolves its own credentials from the environment (for example
 * `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `OPENROUTER_API_KEY`, `GEMINI_API_KEY`).
 * The harness never hardcodes one vendor; the operator picks `provider/model-id`
 * on the command line and supplies that provider's key.
 *
 * The provider lists are an application setting (`[providers]` in
 * `benchwarmer.toml`, see docs/configuration.md). They reach this process as
 * `BENCHWARMER_PROVIDER_ALLOW` and `BENCHWARMER_PROVIDER_DENY`, comma-separated
 * provider ids: the application sets both for every harness it starts, and an
 * operator running the harness by hand sets them the same way. An empty or
 * absent allow list means all supported providers; deny removes ids from
 * whatever allow leaves. Project exclusions always take precedence.
 *
 * A provider's endpoint can be redirected through a pass-through gateway (one
 * that accepts the vendor's own request format and swaps credentials) by
 * setting its base URL variable, for example `ANTHROPIC_BASE_URL`. The
 * provider id, catalog, and cost estimates are unchanged; only the host the
 * requests go to differs, and the run report records it.
 */

import { builtinProviders } from '@earendil-works/pi-ai/providers/all';
import { createModels, type MutableModels, type Provider } from '@earendil-works/pi-ai/models';

export const PROVIDER_ALLOW_ENV = 'BENCHWARMER_PROVIDER_ALLOW';
export const PROVIDER_DENY_ENV = 'BENCHWARMER_PROVIDER_DENY';

const EXCLUDED_PROVIDERS: ReadonlySet<string> = new Set(['groq', 'xai', 'x-ai']);

export function supportedModelId(id: string): boolean {
	return !id.toLowerCase().split('/').slice(0, -1).some((namespace) => EXCLUDED_PROVIDERS.has(namespace));
}

/** The operator's provider lists as read from `env`; both empty when unset. */
export interface ProviderLists {
	allow: ReadonlySet<string>;
	deny: ReadonlySet<string>;
}

function parseIdList(value: string | undefined): ReadonlySet<string> {
	return new Set(
		(value ?? '')
			.split(',')
			.map((id) => id.trim())
			.filter((id) => id.length > 0)
	);
}

export function providerLists(env: NodeJS.ProcessEnv = process.env): ProviderLists {
	return { allow: parseIdList(env[PROVIDER_ALLOW_ENV]), deny: parseIdList(env[PROVIDER_DENY_ENV]) };
}

/** Whether `provider` may be registered under `lists`. */
export function providerAllowed(provider: string, lists: ProviderLists): boolean {
	if (EXCLUDED_PROVIDERS.has(provider.toLowerCase()) || lists.deny.has(provider)) return false;
	return lists.allow.size === 0 || lists.allow.has(provider);
}

/** Environment variables pi-ai reads for the most common providers, for diagnostics only. */
export const COMMON_PROVIDER_KEYS: Readonly<Record<string, readonly string[]>> = {
	anthropic: ['ANTHROPIC_API_KEY'],
	openai: ['OPENAI_API_KEY'],
	openrouter: ['OPENROUTER_API_KEY'],
	google: ['GEMINI_API_KEY', 'GOOGLE_API_KEY'],
	mistral: ['MISTRAL_API_KEY'],
	deepseek: ['DEEPSEEK_API_KEY'],
	together: ['TOGETHER_API_KEY'],
	fireworks: ['FIREWORKS_API_KEY']
};

/** Environment variables that redirect a provider's requests to another base URL. */
export const PROVIDER_BASE_URL_ENV: Readonly<Record<string, string>> = {
	anthropic: 'ANTHROPIC_BASE_URL',
	openai: 'OPENAI_BASE_URL',
	openrouter: 'OPENROUTER_BASE_URL',
	google: 'GEMINI_BASE_URL',
	mistral: 'MISTRAL_BASE_URL'
};

/** The base URL override for `provider` in `env`, with a trailing slash removed, or null. */
export function providerBaseUrlOverride(provider: string, env: NodeJS.ProcessEnv = process.env): string | null {
	const name = PROVIDER_BASE_URL_ENV[provider];
	const value = name ? env[name]?.trim() : undefined;
	if (!value) return null;
	if (!/^https?:\/\//.test(value)) {
		throw new Error(`${name} must be an http(s) URL, got "${value}".`);
	}
	return value.replace(/\/+$/, '');
}

function configureProvider(provider: Provider, override: string | null): Provider {
	const prepare = <T extends { id: string; baseUrl: string }>(models: readonly T[]): T[] =>
		models.filter((model) => supportedModelId(model.id)).map((model) =>
			override ? { ...model, baseUrl: override } : model
		);
	const getAllModels = provider.getAllModels?.bind(provider);
	return {
		...provider,
		...(override ? { baseUrl: override } : {}),
		getModels: () => prepare(provider.getModels()),
		...(getAllModels ? { getAllModels: () => prepare(getAllModels()) } : {})
	};
}

/** A models collection with every pi-ai provider the lists in `env` permit, honoring base URL overrides. */
export function createHarnessModels(env: NodeJS.ProcessEnv = process.env): MutableModels {
	const models = createModels();
	const lists = providerLists(env);
	for (const provider of builtinProviders()) {
		if (!providerAllowed(provider.id, lists)) continue;
		const override = providerBaseUrlOverride(provider.id, env);
		models.setProvider(configureProvider(provider, override));
	}
	return models;
}

export function providerIds(env: NodeJS.ProcessEnv = process.env): string[] {
	return createHarnessModels(env)
		.getProviders()
		.map((provider) => provider.id)
		.sort();
}

/** Common providers whose key is present in `env`, so an operator can see what a run can use. */
export function providersWithKeys(env: NodeJS.ProcessEnv = process.env): string[] {
	return Object.entries(COMMON_PROVIDER_KEYS)
		.filter(([, names]) => names.some((name) => Boolean(env[name])))
		.map(([provider]) => provider)
		.sort();
}

/** The message shown when the chosen provider has no key in the environment. */
export function missingKeyHint(provider: string, env: NodeJS.ProcessEnv = process.env): string | null {
	const names = COMMON_PROVIDER_KEYS[provider];
	if (!names || names.some((name) => Boolean(env[name]))) return null;
	return `No key for provider "${provider}" in the environment; set ${names.join(' or ')}. Providers with keys present: ${providersWithKeys(env).join(', ') || 'none'}.`;
}
