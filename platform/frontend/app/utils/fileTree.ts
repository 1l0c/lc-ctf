/** Turns a flat list of file paths into the rows of a folder tree, for the source browser. */

export interface TreeRow {
  kind: 'folder' | 'file'
  /** Full path of the file, or of the folder (without a trailing slash). */
  path: string
  /** Last segment, shown in the tree. */
  name: string
  /** Nesting level: 0 for the top. */
  depth: number
}

interface Node {
  folders: Map<string, Node>
  files: { name: string; path: string }[]
}

const emptyNode = (): Node => ({ folders: new Map(), files: [] })

/**
 * Rows in display order: inside each folder, sub-folders first then files, both in the order
 * the lab lists them. Folders in `collapsed` keep their own row but hide what is below them.
 */
export function fileTreeRows(paths: readonly string[], collapsed: ReadonlySet<string>): TreeRow[] {
  const root = emptyNode()
  for (const path of paths) {
    const parts = path.split('/').filter(Boolean)
    const name = parts.pop()
    if (!name) continue
    let node = root
    for (const part of parts) {
      if (!node.folders.has(part)) node.folders.set(part, emptyNode())
      node = node.folders.get(part)!
    }
    node.files.push({ name, path })
  }

  const rows: TreeRow[] = []
  const walk = (node: Node, prefix: string, depth: number) => {
    for (const [name, child] of node.folders) {
      const path = prefix ? `${prefix}/${name}` : name
      rows.push({ kind: 'folder', path, name, depth })
      if (!collapsed.has(path)) walk(child, path, depth + 1)
    }
    for (const file of node.files)
      rows.push({ kind: 'file', path: file.path, name: file.name, depth })
  }
  walk(root, '', 0)
  return rows
}

/** The folders that contain `path`, outermost first: 'a/b/c.py' gives ['a', 'a/b']. */
export function parentFolders(path: string): string[] {
  const parts = path.split('/').filter(Boolean).slice(0, -1)
  return parts.map((_, i) => parts.slice(0, i + 1).join('/'))
}
