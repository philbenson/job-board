import type { ModelProvider } from '../../api/modelProviders.ts'

/**
 * Says whose key a request runs on and who is sent it. The sentence has no end: the
 * caller goes on with what is sent. The provider is named where a key is saved. Where
 * none is, or it is not known yet whose it is, the words are general.
 */
export function sentOnYourKey(provider: ModelProvider | null): string {
  const key = provider === null ? 'key' : `${provider.name} key`
  return `It runs on your own ${key}, which pays for it. ${provider?.name ?? 'The model’s provider'} is sent`
}
