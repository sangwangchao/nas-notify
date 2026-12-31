import { execFileSync } from 'node:child_process'
import { copyFileSync, mkdirSync, rmSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const distDir = resolve(root, 'dist')
const tscBin = resolve(root, 'node_modules', '.bin', process.platform === 'win32' ? 'tsc.cmd' : 'tsc')

rmSync(distDir, { recursive: true, force: true })
mkdirSync(distDir, { recursive: true })

// 1. Build ESM + .d.ts
execFileSync(tscBin, ['-p', resolve(root, 'tsconfig.json')], { stdio: 'inherit', shell: process.platform === 'win32' })

// 2. Build CJS
execFileSync(
  tscBin,
  [
    resolve(root, 'src/index.ts'),
    '--target',
    'ES2022',
    '--module',
    'CommonJS',
    '--moduleResolution',
    'node',
    '--strict',
    '--esModuleInterop',
    '--skipLibCheck',
    '--outDir',
    resolve(distDir, 'cjs'),
  ],
  { stdio: 'inherit', shell: process.platform === 'win32' }
)

copyFileSync(resolve(distDir, 'esm/index.js'), resolve(distDir, 'nas-notify-sdk.mjs'))
copyFileSync(resolve(distDir, 'esm/index.d.ts'), resolve(distDir, 'nas-notify-sdk.d.ts'))
copyFileSync(resolve(distDir, 'cjs/index.js'), resolve(distDir, 'nas-notify-sdk.cjs'))

rmSync(resolve(distDir, 'esm'), { recursive: true, force: true })
rmSync(resolve(distDir, 'cjs'), { recursive: true, force: true })

console.log('Built dist/nas-notify-sdk.{mjs,cjs,d.ts}')
