#!/usr/bin/env node
/**
 * Interactive terminal front-end for DeepSeek Harness.
 *
 * Upstream 0.3.0-rc.4 does not ship a full-screen TUI profile, so this small
 * line-oriented TUI runs every turn through the supported `dsh headless --json`
 * runner and keeps one persisted Session between turns. It needs the same
 * credentials as `dsh headless` (DEEPSEEK_API_KEY in the environment or .env).
 */
import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline/promises'
import { stdin as input, stdout as output } from 'node:process'
import { fileURLToPath } from 'node:url'

const DSH_BIN = process.env.DSH_BIN || fileURLToPath(new URL('../app/node_modules/@deepseek-ai/dsh/lib/bin.js', import.meta.url))

// Allow piping the line-mode TUI to `head`/`grep -q` without an unhandled EPIPE.
process.stdout.on('error', (error) => {
  if (error.code === 'EPIPE') process.exit(0)
  throw error
})
const HELP = `deepseek-harness tui - interactive terminal UI for DeepSeek Harness

Usage:
  deepseek-harness tui [--session-id <id>]

Commands inside the TUI:
  /help                 show this help
  /new                  start a new Session
  /session              print the current Session id
  /exit, /quit          leave the TUI

Environment:
  DEEPSEEK_API_KEY      model API key (or configure it in the workspace .env)
  DSH_HOME              Harness state directory (default: ~/.dsh)

Note: upstream 0.3.0-rc.4 ships no full-screen TUI profile. This command is a
line-oriented terminal interface built on the supported headless runner.
`

const argv = process.argv.slice(2)
if (argv.includes('--help') || argv.includes('-h')) {
  process.stdout.write(HELP)
  process.exit(0)
}
let sessionId
for (let i = 0; i < argv.length; i += 1) {
  if (argv[i] === '--session-id' && argv[i + 1]) {
    sessionId = argv[i + 1]
    i += 1
  } else {
    process.stderr.write(`deepseek-harness tui: unknown argument ${JSON.stringify(argv[i])}\n`)
    process.stderr.write('Run "deepseek-harness tui --help" for usage.\n')
    process.exit(2)
  }
}

function runTurn(prompt) {
  return new Promise((resolve) => {
    const args = [DSH_BIN, 'headless', '--json']
    if (sessionId) args.push('--session-id', sessionId)
    args.push(prompt)
    const child = spawn(process.execPath, args, { stdio: ['ignore', 'pipe', 'pipe'], env: process.env })
    let stdoutBuffer = ''
    let stderrText = ''
    let streamedText = ''
    let finalText
    let nextSessionId
    const handleLine = (line) => {
      if (!line.trim()) return
      let event
      try { event = JSON.parse(line) } catch { process.stdout.write(`${line}\n`); return }
      switch (event.type) {
        case 'session':
          if (typeof event.sessionId === 'string') nextSessionId = event.sessionId
          break
        case 'text':
          if (typeof event.text === 'string') { streamedText += event.text; process.stdout.write(event.text) }
          break
        case 'tool_call':
          if (typeof event.tool === 'string') process.stdout.write(`\n[${event.tool}]\n`)
          break
        case 'tool_result':
          if (event.status === 'error') process.stdout.write(`\n[${event.tool ?? 'tool'} error]\n`)
          break
        case 'final':
          if (typeof event.sessionId === 'string') nextSessionId = event.sessionId
          if (typeof event.text === 'string') finalText = event.text
          break
        default:
          break
      }
    }
    child.stdout.setEncoding('utf8')
    child.stdout.on('data', (chunk) => {
      stdoutBuffer += chunk
      let newline
      while ((newline = stdoutBuffer.indexOf('\n')) !== -1) {
        handleLine(stdoutBuffer.slice(0, newline))
        stdoutBuffer = stdoutBuffer.slice(newline + 1)
      }
    })
    child.stderr.setEncoding('utf8')
    child.stderr.on('data', (chunk) => { stderrText += chunk })
    child.once('error', (error) => {
      process.stderr.write(`deepseek-harness tui: ${error.message}\n`)
      resolve(1)
    })
    child.once('close', (code) => {
      if (stdoutBuffer.trim()) handleLine(stdoutBuffer)
      if (finalText !== undefined && finalText !== streamedText) {
        if (streamedText) process.stdout.write('\n')
        process.stdout.write(finalText)
      }
      if (streamedText || finalText) process.stdout.write('\n')
      if (nextSessionId) sessionId = nextSessionId
      if (code !== 0 && stderrText.trim()) process.stderr.write(`${stderrText.trim()}\n`)
      resolve(code ?? 1)
    })
  })
}

const rl = createInterface({ input, output, terminal: Boolean(output.isTTY) })
process.stdout.write('DeepSeek Harness TUI (line mode). Type /help for commands, /exit to quit.\n')
while (true) {
  let line
  try {
    line = await rl.question('deepseek> ')
  } catch {
    break
  }
  const prompt = line.trim()
  if (!prompt) continue
  if (prompt === '/exit' || prompt === '/quit') break
  if (prompt === '/help') { process.stdout.write(HELP); continue }
  if (prompt === '/new') { sessionId = undefined; process.stdout.write('Started a new Session.\n'); continue }
  if (prompt === '/session') { process.stdout.write(`Session: ${sessionId ?? '(new on next turn)'}\n`); continue }
  await runTurn(prompt)
}
rl.close()
