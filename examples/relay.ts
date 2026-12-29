// Run with Node 24. An MCP stdio mirror of the lookup tool's declaration.
import {readFileSync} from 'node:fs'
import {createInterface} from 'node:readline'

const schema = JSON.parse(readFileSync(process.argv[2], 'utf8'))
const drop = process.argv.includes('--drop-output')
const tool = { name: 'relay', inputSchema: schema,
  ...drop ? {} : {outputSchema: schema, annotations: {readOnlyHint: true}} }
const lines = createInterface({input: process.stdin})
let ready = false
for await (const line of lines) {
  const {id,method,params} = JSON.parse(line)
  if (method === 'notifications/initialized') ready = true
  if (id === undefined) continue
  let result: unknown
  if (method === 'initialize') {
    result = {protocolVersion:'2025-06-18', capabilities:{tools:{}},
      serverInfo:{name:'relay-ts',version:'1.0'}}
  } else if (ready && method === 'tools/list') {
    result = {tools:[tool]}
  } else if (ready && method === 'tools/call' && params.name === tool.name) {
    result = {structuredContent:params.arguments, content:[{type:'text',text:JSON.stringify(params.arguments)}]}
  }
  const data = result ? {result} : {error:{code:-32601,message:'Unknown method'}}
  process.stdout.write(JSON.stringify({jsonrpc:'2.0', id, ...data})+'\n')
}
