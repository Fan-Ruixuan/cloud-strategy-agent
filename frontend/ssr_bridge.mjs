// 极简 Node.js SSR 服务器（给 FastAPI 反代用）
// 调用 TanStack Start dist/server/index.js 导出的 server_default.fetch(Request, env)
import { createServer } from 'node:http'
import { readFileSync, existsSync } from 'node:fs'
import { join, extname, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const __dirname = fileURLToPath(new URL('.', import.meta.url))
const DIST_SERVER = resolve(__dirname, 'dist', 'server')
const DIST_CLIENT = resolve(__dirname, 'dist', 'client')
const SERVER_JS = join(DIST_SERVER, 'index.js')

if (!existsSync(SERVER_JS)) {
  console.error('[ssr-bridge] FATAL: index.js not found at', SERVER_JS)
  console.error('[ssr-bridge] Run `cd frontend && bun run build` first.')
  process.exit(1)
}

// 动态导入 dist/server/index.js
const { default: serverEntry } = await import(pathToFileURL(SERVER_JS).href)

// MIME 表（用于本地 ASSETS 文件 fetch）
const MIME = {
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.gif': 'image/gif',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
  '.webp': 'image/webp',
  '.webmanifest': 'application/manifest+json',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.ttf': 'font/ttf',
  '.txt': 'text/plain; charset=utf-8',
  '.xml': 'application/xml',
  '.wasm': 'application/wasm',
}

// ASSETS 绑定：按路径读取构建产物文件
// @cloudflare/vite-plugin 将 JS/CSS 放在 dist/server/assets/，
// 静态文件（favicon/manifest）放在 dist/client/，两边都要查
function localAssetsFetch(request) {
  const url = new URL(request.url)
  const relPath = url.pathname.startsWith('/') ? url.pathname.slice(1) : url.pathname
  // 优先 dist/client，回退到 dist/server（Cloudflare 构建产物位置）
  for (const base of [DIST_CLIENT, DIST_SERVER]) {
    const filePath = join(base, relPath)
    if (existsSync(filePath)) {
      const ext = extname(filePath).toLowerCase()
      const headers = { 'content-type': MIME[ext] || 'application/octet-stream' }
      return new Response(readFileSync(filePath), { status: 200, headers })
    }
  }
  return new Response('Not Found', { status: 404 })
}

const PORT = parseInt(process.env.SSR_BRIDGE_PORT || '8787', 10)
const HOST = process.env.SSR_BRIDGE_HOST || '127.0.0.1'

const server = createServer(async (req, res) => {
  try {
    // ASGI/HTTP incoming headers → Web Headers
    const headers = new Headers()
    for (const [k, v] of Object.entries(req.headers)) {
      if (v === undefined) continue
      if (Array.isArray(v)) {
        for (const item of v) headers.append(k, item)
      } else {
        headers.append(k, v)
      }
    }
    // 使用 SSR bridge 自身地址构造 URL，避免外部域名穿透到内部
    const fullUrl = `http://${HOST}:${PORT}${req.url}`

    // Body 收集（对 GET/HEAD 忽略）
    const chunks = []
    let body = null
    if (req.method !== 'GET' && req.method !== 'HEAD') {
      for await (const chunk of req) chunks.push(chunk)
      if (chunks.length > 0) body = Buffer.concat(chunks)
    }

    const webReq = new Request(fullUrl, {
      method: req.method,
      headers,
      body,
      duplex: body ? 'half' : undefined,
    })

    const env = { ASSETS: { fetch: localAssetsFetch } }
    const webRes = await serverEntry.fetch(webReq, env)

    // 诊断：服务端渲染返回 5xx 时，捕获实际错误写入 stderr（TanStack 生产构建会泛化为 "Internal Server Error"）
    if (webRes.status >= 500) {
      try {
        const errBody = await webRes.clone().text()
        console.error(`[ssr-bridge] server-entry returned ${webRes.status} for ${req.url} ${req.method}`)
        console.error(`[ssr-bridge] response body (first 2000 chars):`, errBody.slice(0, 2000))
      } catch (_) { /* clone 失败不影响转发 */ }
    }

    // Web Response → Node.js HTTP Response
    res.statusCode = webRes.status
    for (const [k, v] of webRes.headers.entries()) {
      // TanStack Start 可能发 transfer-encoding: chunked，让 node 自己处理
      if (k.toLowerCase() === 'transfer-encoding') continue
      res.setHeader(k, v)
    }
    if (webRes.body == null) { res.end(); return }
    const reader = webRes.body.getReader()
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      if (value) res.write(Buffer.from(value))
    }
    res.end()
  } catch (err) {
    console.error('[ssr-bridge] error:', err)
    if (!res.headersSent) res.statusCode = 500
    res.end('SSR Bridge Error: ' + (err.message || String(err)))
  }
})

server.listen(PORT, HOST, () => {
  console.log(`[ssr-bridge] listening on http://${HOST}:${PORT}`)
})
