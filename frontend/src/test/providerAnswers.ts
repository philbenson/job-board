import type { ModelProvider, ModelProvidersBody } from '../api/modelProviders.ts'

export const MODEL_PROVIDERS_URL = '/api/model-providers'

// The addresses are the service's own, since what the page links to is tested.
// The advice is not the service's own words, so that a test shows whose the page says.
// The costs, in cents, are near the service's own and not held to them, and differ
// from one provider to the next in every line.
export const ANTHROPIC: ModelProvider = {
  code: 'anthropic',
  name: 'Anthropic',
  model: 'Claude Opus 5.5',
  not_permitted_advice: '',
  keys_page: { name: 'API keys page', address: 'https://platform.claude.com/keys/api-keys' },
  turn_off_page: { name: 'API keys page', address: 'https://platform.claude.com/keys/api-keys' },
  limits_page: {
    name: 'Spend limits page',
    address: 'https://platform.claude.com/spending/spend-limits',
  },
  usage_page: { name: 'Usage page', address: 'https://platform.claude.com/spending/api-usage' },
  prices_page: {
    name: 'current prices',
    address: 'https://platform.claude.com/docs/en/about-claude/pricing',
  },
  prices_read_on: '2026-12-24',
  costs: {
    hundred_ratings: 328,
    interview: 188,
    question: 8,
    longest_question: 100,
    brief: 10,
    longest_brief: 27,
    tailored_resume: 13,
    longest_tailored_resume: 28,
    longest_day: 2_122,
  },
}

export const OPENAI: ModelProvider = {
  code: 'openai',
  name: 'OpenAI',
  model: 'GPT-6.2 Sol',
  not_permitted_advice: '',
  keys_page: { name: 'API keys page', address: 'https://platform.openai.com/api-keys' },
  turn_off_page: { name: 'API keys page', address: 'https://platform.openai.com/api-keys' },
  limits_page: {
    name: 'Limits page',
    address: 'https://platform.openai.com/settings/organization/limits',
  },
  usage_page: {
    name: 'Usage page',
    address: 'https://platform.openai.com/settings/organization/usage',
  },
  prices_page: {
    name: 'current prices',
    address: 'https://developers.openai.com/api/docs/pricing',
  },
  prices_read_on: '2026-12-23',
  costs: {
    hundred_ratings: 143,
    interview: 82,
    question: 3,
    longest_question: 42,
    brief: 4,
    longest_brief: 12,
    tailored_resume: 6,
    longest_tailored_resume: 16,
    longest_day: 880,
  },
}

export const GOOGLE: ModelProvider = {
  code: 'google',
  name: 'Google',
  model: 'Gemini Neon',
  not_permitted_advice: 'The cause may be the billing of its project. If it is not, make another key.',
  keys_page: { name: 'API keys page', address: 'https://aistudio.google.com/api-keys' },
  turn_off_page: {
    name: 'credentials page',
    address: 'https://console.cloud.google.com/apis/credentials',
  },
  limits_page: { name: 'Spend page', address: 'https://aistudio.google.com/spend' },
  usage_page: { name: 'Usage page', address: 'https://aistudio.google.com/usage' },
  prices_page: { name: 'current prices', address: 'https://aistudio.google.com/docs/pricing' },
  prices_read_on: '2026-12-22',
  costs: {
    hundred_ratings: 260,
    interview: 140,
    question: 5,
    longest_question: 66,
    brief: 7,
    longest_brief: 18,
    tailored_resume: 9,
    longest_tailored_resume: 21,
    longest_day: 1_225,
  },
}

/** The three providers a person can save a key of, as the service answers them. */
export const OFFERED: ModelProvidersBody = {
  providers: [ANTHROPIC, OPENAI, GOOGLE],
  ratings_a_day: 100,
  questions_a_day: 20,
  briefs_a_day: 10,
  tailored_resumes_a_day: 10,
}

/** The service's answer of what is offered, which a test of anything else leaves as it is. */
export function providersAnswer(body: ModelProvidersBody = OFFERED): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(body), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    }),
  )
}
