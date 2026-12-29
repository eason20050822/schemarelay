import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { viteSingleFile } from 'vite-plugin-singlefile'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import path from 'node:path'

export default defineConfig(({ mode }) => {
  const offline = mode === 'offline'
  return {
    base: './',
    plugins: [
      react(),
      ...(offline ? [viteSingleFile()] : []),
      {
        name: 'portable-output',
        apply: 'build',
        async closeBundle() {
          const file = offline ? 'dist-offline/licenses.txt' : 'dist/licenses.txt'
          const notices = (
            await Promise.all(
              [
                file,
                'node_modules/@fontsource-variable/manrope/LICENSE',
                'node_modules/@fontsource/ibm-plex-mono/LICENSE',
              ].map((p) => readFile(p, 'utf8')),
            )
          ).join('\n\n')
          await writeFile(file, notices)
          if (!offline) return
          const dest = path.resolve('../standalone')
          await mkdir(dest, { recursive: true })
          const html = await readFile('dist-offline/index.html', 'utf8')
          const tail = '<!--\n' + notices.replaceAll('-->', '--&gt;') + '\n-->'
          await writeFile(path.join(dest, 'SchemaRelay.html'), html + tail + '\n')
        },
      },
    ],
    build: {
      outDir: offline ? 'dist-offline' : 'dist',
      chunkSizeWarningLimit: 4200,
      target: 'es2022',
      license: { fileName: 'licenses.txt' },
    },
  }
})
