import type { ModelProvider } from '../api/modelProviders.ts'

/**
 * Who runs the model on the person's key, inside a sentence and at the start of
 * one: by name where a key is saved, and in general words where none is, or it
 * is not known yet whose it is.
 */
export function providerWords(provider: ModelProvider | null): { inside: string; first: string } {
  return provider === null
    ? { inside: 'the model’s provider', first: 'The model’s provider' }
    : { inside: provider.name, first: provider.name }
}

/** Who pays for what a model is asked, and who is sent it: what that is comes next. */
export function isSentOnYourKey(provider: ModelProvider | null): string {
  const key = provider === null ? 'key' : `${provider.name} key`
  return `It runs on your own ${key}, which pays for it. ${providerWords(provider).first} is sent`
}
