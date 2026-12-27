import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import router from '@/router'

describe('nginx SPA routing', () => {
  it('covers the Vue router routes', () => {
    const config = readFileSync(resolve(process.cwd(), '../devops/prod/nginx.conf'), 'utf8')
    const locations = [...config.matchAll(/location\s+~\s+(\S+)\s*\{([^}]*)\}/g)]
    const spaPatterns = locations
      .filter((match) => match[2]?.includes('try_files $uri /index.html;'))
      .map((match) => new RegExp(match[1]!))
    expect(spaPatterns.length).toBeGreaterThan(0)
    const paths = router
      .getRoutes()
      .map((route) => route.path)
      .filter((path) => path !== '/' && !path.includes(':pathMatch'))
      .map((path) => path.replace(/:[^/]+/g, '123'))
    const missing = paths.filter((path) => !spaPatterns.some((pattern) => pattern.test(path)))
    expect(missing).toEqual([])
  })
})
