import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { asksBeforeLeaving } from '../../test/leaving.ts'
import { AnswerBox } from './AnswerBox.tsx'

function ignore(): void {}

describe('AnswerBox', () => {
  // The box counts the text it is handed. A textarea hands over `\n` alone,
  // but the backend unifies line breaks in whatever it is sent.
  it('counts a Windows line break as the one character the backend stores, so the answer can be sent at the cap', () => {
    render(
      <AnswerBox text={`${'a'.repeat(3_998)}\r\na`} onText={ignore} held={false} questionId={null} onSend={ignore} />,
    )

    expect(screen.getByLabelText('Your answer')).toHaveAccessibleDescription('4,000 of 4,000 characters')
    expect(screen.getByRole('button', { name: 'Send' })).toHaveAttribute('aria-disabled', 'false')
  })

  it('holds Send, and has nothing to ask before the page is left, with a text that shows nothing', () => {
    render(
      <AnswerBox text={'\u2800\u200B'} onText={ignore} held={false} questionId={null} onSend={ignore} />,
    )

    expect(screen.getByRole('button', { name: 'Send' })).toHaveAttribute('aria-disabled', 'true')
    expect(asksBeforeLeaving()).toBe(false)
  })

  it('has the browser ask before the page is left with words in it, and not with none', () => {
    const boxWith = (text: string) => (
      <AnswerBox text={text} onText={ignore} held={false} questionId={null} onSend={ignore} />
    )
    const { rerender, unmount } = render(boxWith(' \n'))
    expect(asksBeforeLeaving()).toBe(false)

    rerender(boxWith('Mostly in small teams'))
    expect(asksBeforeLeaving()).toBe(true)

    unmount()
    expect(asksBeforeLeaving()).toBe(false)
  })
})
