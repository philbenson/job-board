import type { ComponentType, Ref } from 'react'
import { type ModelProvidersBody, type ProviderCode, providerOf } from '../../api/modelProviders.ts'
import { AnthropicSteps } from './AnthropicSteps.tsx'
import { GoogleSteps } from './GoogleSteps.tsx'
import type { StepsProps } from './KeyStepParts.tsx'
import { OpenAISteps } from './OpenAISteps.tsx'

// Keyed by code, so a provider the backend adds fails the type check until it has its steps.
const STEPS: Record<ProviderCode, ComponentType<StepsProps>> = {
  anthropic: AnthropicSteps,
  openai: OpenAISteps,
  google: GoogleSteps,
}

/**
 * How a person with no account gets a key of the chosen provider: what one is,
 * the steps, what it costs, and which step puts a refusal right. It folds away,
 * and whether it is open is its parent's to say, which hears each time the
 * person opens or folds it.
 *
 * The steps name a provider's pages and buttons as its documentation does.
 * Where the documentation is silent they say what to look for instead.
 */
export function KeySetup({
  ref,
  open,
  onToggle,
  offered,
  chosen,
}: {
  ref?: Ref<HTMLDetailsElement>
  open: boolean
  onToggle: (open: boolean) => void
  offered: ModelProvidersBody
  chosen: ProviderCode
}) {
  const Steps = STEPS[chosen]
  return (
    <details
      ref={ref}
      open={open}
      onToggle={(event) => {
        onToggle(event.currentTarget.open)
      }}
    >
      <summary>How to get a key</summary>
      <Steps offered={offered} provider={providerOf(offered, chosen)} />
    </details>
  )
}
