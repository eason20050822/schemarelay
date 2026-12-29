// A real stdio proxy. Keep process diagnostics on stderr, never in the MCP byte stream.
import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'
const schema = process.argv[2]
if (!schema) throw new Error('expected a JSON Schema path')
const upstream = spawn('python', ['-m', 'schemarelay.proxy', '--schema', schema], {
  stdio: ['pipe', 'pipe', 'inherit'],
  windowsHide: true,
})
const drop = process.argv.includes('--drop-output')
process.stdin.pipe(upstream.stdin)
upstream.on('error', (err) => {
  console.error(err.message)
  process.exitCode = 1
})
upstream.on('close', (code) => {
  process.exitCode = code ?? 1
})
for await (const line of createInterface({ input: upstream.stdout })) {
  const reply = JSON.parse(line)
  if (drop && Array.isArray(reply.result?.tools)) {
    reply.result.tools = reply.result.tools.map(
      ({ outputSchema, annotations, ...tool }: Record<string, unknown>) => tool,
    )
  }
  process.stdout.write(JSON.stringify(reply) + '\n')
}
