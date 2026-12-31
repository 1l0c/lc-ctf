import { describe, expect, it } from 'vitest'
import { fileTreeRows, parentFolders } from '~/utils/fileTree'

describe('fileTreeRows', () => {
  const paths = ['shop/views.py', 'shop/templates/shop/index.html', 'manage.py', 'shop/models.py']

  it('nests files under their folders, folders first, keeping the listed order', () => {
    const rows = fileTreeRows(paths, new Set())
    expect(
      rows.map((r) => `${'  '.repeat(r.depth)}${r.kind === 'folder' ? r.name + '/' : r.name}`),
    ).toEqual([
      'shop/',
      '  templates/',
      '    shop/',
      '      index.html',
      '  views.py',
      '  models.py',
      'manage.py',
    ])
    expect(rows.find((r) => r.name === 'index.html')!.path).toBe('shop/templates/shop/index.html')
  })

  it('hides what is under a collapsed folder but keeps its row', () => {
    const rows = fileTreeRows(paths, new Set(['shop/templates']))
    expect(rows.map((r) => r.path)).toEqual([
      'shop',
      'shop/templates',
      'shop/views.py',
      'shop/models.py',
      'manage.py',
    ])
  })

  it('handles no files and stray slashes', () => {
    expect(fileTreeRows([], new Set())).toEqual([])
    expect(fileTreeRows(['/a//b.py', ''], new Set()).map((r) => r.name)).toEqual(['a', 'b.py'])
  })
})

describe('parentFolders', () => {
  it('lists the folders above a file, outermost first', () => {
    expect(parentFolders('a/b/c.py')).toEqual(['a', 'a/b'])
    expect(parentFolders('manage.py')).toEqual([])
  })
})
