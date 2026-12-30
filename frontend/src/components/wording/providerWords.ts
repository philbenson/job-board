import type { ModelProvider } from '../../api/modelProviders.ts'

/**
 * Who pays for what a model is asked, and who is sent it: what that is comes
 * next. By name where a key is saved, and in general words where none is, or it
 * is not known yet whose it is.
 */
export function isSentOnYourKey(provider: ModelProvider | null): string {
  const key = provider === null ? 'key' : `${provider.name} key`
  return `It runs on your own ${key}, which pays for it. ${provider?.name ?? 'The model’s provider'} is sent`
}
