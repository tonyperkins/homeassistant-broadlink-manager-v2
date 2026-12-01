/**
 * Parse SSE `data: <json>` events from /api/commands/learn/direct/stream.
 *
 * Kept framework-free so it can be unit tested directly with `node --test`.
 */
export function parseDirectLearningStream(text) {
  const result = {
    lastStatus: '',
    lastMessage: '',
    errorMessage: '',
    completed: false,
    commandName: ''
  }

  if (typeof text !== 'string' || !text) {
    return result
  }

  for (const rawLine of text.split('\n')) {
    const line = rawLine.trim()
    if (!line.startsWith('data:')) continue

    const payload = line.slice(5).trim()
    if (!payload) continue

    let event
    try {
      event = JSON.parse(payload)
    } catch {
      continue
    }

    if (!event || typeof event !== 'object') continue

    if (event.status) {
      result.lastStatus = event.status
    }
    if (event.message) {
      result.lastMessage = event.message
    }
    if (event.status === 'error') {
      result.errorMessage = event.message || 'Learning failed'
    }
    if (event.status === 'complete') {
      result.completed = true
      result.commandName = event.command_name || ''
    }
  }

  return result
}

export function extractErrorMessage(error, fallback = 'Error learning command') {
  const data = error?.response?.data
  if (data) {
    if (typeof data === 'object' && data.error) {
      return data.error
    }
    if (typeof data === 'string') {
      try {
        const parsed = JSON.parse(data)
        if (parsed?.error) return parsed.error
        if (parsed?.message) return parsed.message
      } catch {
        const stream = parseDirectLearningStream(data)
        if (stream.errorMessage) return stream.errorMessage
      }
    }
  }
  return error?.message || fallback
}
