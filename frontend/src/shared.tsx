import { useEffect, useState } from 'react'
import { Check, Copy, ChevronDown, Braces } from 'lucide-react'
import { pretty } from './data'

async function copy(text: string) {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text)
      return
    } catch {
      /* fallback for file: */
    }
  }
  const box = document.createElement('textarea')
  box.value = text
  box.style.cssText = 'position:fixed;opacity:0;top:0'
  document.body.appendChild(box)
  try {
    box.select()
    if (!document.execCommand('copy')) throw Error()
  } finally {
    box.remove()
  }
}
export function CopyButton({
  text,
  label,
  primary = false,
}: {
  text: string
  label: string
  primary?: boolean
}) {
  const [msg, setMsg] = useState('')
  useEffect(() => {
    if (!msg) return
    const id = setTimeout(() => setMsg(''), 2100)
    return () => clearTimeout(id)
  }, [msg])
  return (
    <button
      className={'btn ' + (primary ? 'primary' : '')}
      aria-label={label}
      onClick={async () => {
        try {
          await copy(text)
          setMsg('已复制')
        } catch {
          setMsg('复制失败')
        }
      }}
    >
      {msg === '已复制' ? <Check size={15} /> : <Copy size={15} />}
      {msg || label}
    </button>
  )
}
export function Json({ value, mark = '' }: { value: unknown; mark?: string }) {
  const lines = pretty(value)
    .replace(/\[\n\s*("[\w-]+")\n\s*\]/g, '[$1]')
    .split('\n')
  return (
    <pre className="source">
      {lines.map((line, i) => (
        <span key={i} className={mark && line.includes('"' + mark + '"') ? 'hotline' : ''}>
          <i>{i + 1}</i>
          <code>
            {line.split(/("(?:[^"\\]|\\.)*"|\b(?:true|false|null|\d+)\b)/g).map((v, j) =>
              j % 2 ? (
                <b
                  key={j}
                  className={
                    v.startsWith('"')
                      ? j === 1 && line.trimStart().startsWith(v + ':')
                        ? 'prop'
                        : 'literal'
                      : 'number'
                  }
                >
                  {v}
                </b>
              ) : (
                v
              ),
            )}
          </code>
        </span>
      ))}
    </pre>
  )
}
export function Raw({ label = '原始请求与响应', value }: { label?: string; value: unknown }) {
  return (
    <details className="raw">
      <summary>
        <Braces size={15} />
        {label}
        <ChevronDown size={15} />
      </summary>
      <pre>{pretty(value)}</pre>
    </details>
  )
}
