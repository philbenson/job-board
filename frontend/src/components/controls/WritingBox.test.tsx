import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { WritingBox } from './WritingBox.tsx'

const onSend = vi.fn()

function Box({ does, held = false }: { does?: 'save' | 'send'; held?: boolean }) {
  const [text, setText] = useState('')
  return (
    <WritingBox
      label="Words"
      cap={3}
      rows={3}
      text={text}
      onText={setText}
      held={held}
      aboutId={null}
      send="Go"
      does={does}
      onSend={onSend}
    />
  )
}

describe('WritingBox', () => {
  it.each([
    ['save', 'Nothing was saved: ', 'Shorten it, then save again.'],
    ['send', 'Nothing was sent: ', 'Shorten it, then send again.'],
  ] as const)('says why a press to %s does nothing, until the text changes', async (does, nothing, then) => {
    onSend.mockReset()
    const user = userEvent.setup()
    render(<Box does={does} />)
    const box = screen.getByLabelText('Words')
    const button = screen.getByRole('button', { name: 'Go' })
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    await user.click(button)
    expect(screen.getByRole('alert')).toHaveTextContent(`${nothing}the box is empty.`)
    await user.type(box, 'words')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    await user.click(button)
    expect(screen.getByRole('alert')).toHaveTextContent(
      `${nothing}the text is 2 characters too long. ${then}`,
    )
    expect(onSend).not.toHaveBeenCalled()

    await user.type(box, '{Backspace}{Backspace}')
    await user.click(button)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(onSend).toHaveBeenCalledTimes(1)
  })

  it('says nothing for a press while it is held, since the page says what it waits for', async () => {
    const user = userEvent.setup()
    render(<Box held />)

    await user.click(screen.getByRole('button', { name: 'Go' }))

    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})
