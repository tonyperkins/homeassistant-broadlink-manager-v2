/**
 * Framework-free unit tests for Direct Learning SSE parsing and error extraction.
 *
 * Run with: npm test
 */

import { strict as assert } from 'node:assert'
import { test } from 'node:test'
import {
  parseDirectLearningStream,
  extractErrorMessage
} from '../src/utils/directLearningStream.js'

test('parses an immediate error SSE event', () => {
  const body =
    'data: {"status": "starting", "message": "Initializing..."}\n\n' +
    'data: {"status": "connecting", "message": "Connecting to device..."}\n\n' +
    'data: {"status": "error", "message": "Could not get connection info"}\n\n'

  const parsed = parseDirectLearningStream(body)
  assert.equal(parsed.completed, false)
  assert.equal(parsed.lastStatus, 'error')
  assert.equal(parsed.errorMessage, 'Could not get connection info')
})

test('parses a complete SSE stream', () => {
  const body =
    'data: {"status": "starting", "message": "Initializing..."}\n\n' +
    'data: {"status": "ready", "message": "Ready to learn IR command"}\n\n' +
    'data: {"status": "captured", "message": "IR command captured"}\n\n' +
    'data: {"status": "complete", "message": "Command learned successfully!", "command_name": "button_1"}\n\n'

  const parsed = parseDirectLearningStream(body)
  assert.equal(parsed.completed, true)
  assert.equal(parsed.errorMessage, '')
  assert.equal(parsed.commandName, 'button_1')
  assert.equal(parsed.lastStatus, 'complete')
})

test('handles empty or non-SSE body without marking complete', () => {
  assert.equal(parseDirectLearningStream('').completed, false)
  assert.equal(parseDirectLearningStream('<html>502 Bad Gateway</html>').completed, false)
  assert.equal(parseDirectLearningStream(null).completed, false)
})

test('ignores malformed JSON lines while keeping valid events', () => {
  const body =
    'data: not-json\n\n' +
    'data: {"status": "error", "message": "Failed to authenticate"}\n\n'

  const parsed = parseDirectLearningStream(body)
  assert.equal(parsed.errorMessage, 'Failed to authenticate')
})

test('extractErrorMessage reads JSON object, JSON string, and SSE error bodies', () => {
  assert.equal(
    extractErrorMessage({ response: { data: { error: 'Device offline' } } }),
    'Device offline'
  )
  assert.equal(
    extractErrorMessage({ response: { data: '{"error":"Missing required fields"}' } }),
    'Missing required fields'
  )
  assert.equal(
    extractErrorMessage({
      response: { data: 'data: {"status":"error","message":"Timeout - no IR signal detected"}\n\n' }
    }),
    'Timeout - no IR signal detected'
  )
  assert.equal(
    extractErrorMessage(new Error('Network Error')),
    'Network Error'
  )
  assert.equal(
    extractErrorMessage({}, 'Fallback message'),
    'Fallback message'
  )
})
