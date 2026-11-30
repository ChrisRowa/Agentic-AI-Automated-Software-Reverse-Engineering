/**
 * Professional Software Architecture & Call Graph Layout Engine
 * Provides deterministic, collision-free layout algorithms for ReactFlow:
 * 1. Layered / Hierarchical Layout (Sugiyama-style topological ranking with crossing reduction)
 * 2. Clustered Architectural Hierarchy Layout (grouped by Container/Module/File)
 * 3. Categorical Tiered Layout (Structural concentric columns/tiers)
 * 4. Call-Depth Ego Subgraph Extractor (configurable Depth 1/2/3/All from Root)
 */

export interface GraphLayoutNode {
  id: string
  label?: string
  node_type?: string
  file_path?: string
  module?: string
  width?: number
  height?: number
  [key: string]: any
}

export interface GraphLayoutEdge {
  id?: string
  source: string
  target: string
  relationship_type?: string
  [key: string]: any
}

export type LayoutAlgorithm = 'hierarchical_lr' | 'hierarchical_tb' | 'clustered' | 'tiered'

/**
 * 1. Hierarchical / Layered Layout
 * Uses topological leveling + BFS rank assignment with layer balancing
 */
export function computeHierarchicalLayout(
  nodes: GraphLayoutNode[],
  edges: GraphLayoutEdge[],
  direction: 'LR' | 'TB' = 'LR'
): Record<string, { x: number; y: number }> {
  if (nodes.length === 0) return {}

  const inDegree: Record<string, number> = {}
  const outDegree: Record<string, number> = {}
  const adj: Record<string, string[]> = {}
  const revAdj: Record<string, string[]> = {}

  nodes.forEach((n) => {
    inDegree[n.id] = 0
    outDegree[n.id] = 0
    adj[n.id] = []
    revAdj[n.id] = []
  })

  const validEdges = edges.filter((e) => inDegree[e.source] !== undefined && inDegree[e.target] !== undefined)

  validEdges.forEach((e) => {
    adj[e.source].push(e.target)
    revAdj[e.target].push(e.source)
    outDegree[e.source] = (outDegree[e.source] || 0) + 1
    inDegree[e.target] = (inDegree[e.target] || 0) + 1
  })

  // Topological rank assignment
  const levels: Record<string, number> = {}
  const visited = new Set<string>()

  // Roots: nodes with inDegree === 0 (or highest outDegree if cycle)
  let roots = nodes.filter((n) => inDegree[n.id] === 0)
  if (roots.length === 0 && nodes.length > 0) {
    const sorted = [...nodes].sort((a, b) => (outDegree[b.id] || 0) - (outDegree[a.id] || 0))
    roots = [sorted[0]]
  }

  const queue: { id: string; level: number }[] = []
  roots.forEach((r) => {
    levels[r.id] = 0
    visited.add(r.id)
    queue.push({ id: r.id, level: 0 })
  })

  let head = 0
  while (head < queue.length) {
    const { id, level } = queue[head++]
    for (const target of adj[id] || []) {
      const nextLevel = level + 1
      if (!visited.has(target)) {
        visited.add(target)
        levels[target] = nextLevel
        queue.push({ id: target, level: nextLevel })
      } else {
        // Longest path leveling (pushes target downstream)
        if (nextLevel > (levels[target] || 0)) {
          levels[target] = nextLevel
        }
      }
    }
  }

  // Assign any disconnected nodes to level 0 or based on node_type
  nodes.forEach((n) => {
    if (levels[n.id] === undefined) {
      if (n.node_type === 'FILE' || n.node_type === 'MODULE') levels[n.id] = 0
      else if (n.node_type === 'CLASS' || n.node_type === 'INTERFACE') levels[n.id] = 1
      else if (n.node_type === 'FUNCTION' || n.node_type === 'METHOD') levels[n.id] = 2
      else levels[n.id] = 3
    }
  })

  // Group nodes by assigned level
  const levelGroups: Record<number, string[]> = {}
  nodes.forEach((n) => {
    const lvl = levels[n.id] || 0
    if (!levelGroups[lvl]) levelGroups[lvl] = []
    levelGroups[lvl].push(n.id)
  })

  // Order nodes within each level by connectivity to minimize edge crossings
  const nodeOrderScore: Record<string, number> = {}
  Object.keys(levelGroups)
    .map(Number)
    .sort((a, b) => a - b)
    .forEach((lvl) => {
      levelGroups[lvl].sort((a, b) => {
        // Average position of upstream parents
        const parentsA = revAdj[a] || []
        const parentsB = revAdj[b] || []
        const avgScoreA = parentsA.length
          ? parentsA.reduce((sum, p) => sum + (nodeOrderScore[p] ?? 0), 0) / parentsA.length
          : 0
        const avgScoreB = parentsB.length
          ? parentsB.reduce((sum, p) => sum + (nodeOrderScore[p] ?? 0), 0) / parentsB.length
          : 0
        return avgScoreA - avgScoreB
      })

      levelGroups[lvl].forEach((id, idx) => {
        nodeOrderScore[id] = idx
      })
    })

  // Spacing constants
  const X_STEP = direction === 'LR' ? 340 : 280
  const Y_STEP = direction === 'LR' ? 100 : 160

  const positions: Record<string, { x: number; y: number }> = {}

  Object.entries(levelGroups).forEach(([lvlStr, nodeIds]) => {
    const lvl = parseInt(lvlStr, 10)
    const count = nodeIds.length
    const totalSpan = (count - 1) * Y_STEP
    const startOffset = -totalSpan / 2

    nodeIds.forEach((id, idx) => {
      if (direction === 'LR') {
        positions[id] = {
          x: lvl * X_STEP + 80,
          y: startOffset + idx * Y_STEP + 350,
        }
      } else {
        positions[id] = {
          x: startOffset + idx * X_STEP + 450,
          y: lvl * Y_STEP + 80,
        }
      }
    })
  })

  return positions
}

/**
 * 2. Clustered Architectural Hierarchy Layout
 * Groups entities by their container (Module or File) and lays out clusters in a structured 2D grid.
 */
export function computeClusteredLayout(
  nodes: GraphLayoutNode[],
  _edges: GraphLayoutEdge[]
): Record<string, { x: number; y: number }> {
  if (nodes.length === 0) return {}

  // Collect known file paths to associate modules with files
  const knownFiles = new Set<string>()
  nodes.forEach((n) => {
    if (n.file_path) knownFiles.add(n.file_path)
  })

  // Group nodes by file_path or module container
  const clusters: Record<string, GraphLayoutNode[]> = {}
  nodes.forEach((n) => {
    let container = 'Core / Root'
    const t = (n.node_type || '').toUpperCase()

    if (n.file_path) {
      container = n.file_path
    } else if (t === 'DEPENDENCY') {
      container = 'External Dependencies'
    } else if (t === 'API') {
      container = 'Exposed Endpoints'
    } else if (t === 'PROJECT') {
      container = 'Project Overview'
    } else if (t === 'MODULE') {
      const lbl = n.label || ''
      const matched = Array.from(knownFiles).find(
        (f) => f === lbl || f.startsWith(lbl + '.') || f.replace(/\.[^/.]+$/, '') === lbl
      )
      if (matched) {
        container = matched
      } else {
        container = 'Modules & Packages'
      }
    } else if (n.module) {
      container = n.module
    }

    if (!clusters[container]) clusters[container] = []
    clusters[container].push(n)
  })

  // Order nodes logically inside each cluster:
  // PROJECT -> PACKAGE -> MODULE -> FILE -> CLASS/INTERFACE -> METHOD -> FUNCTION -> API -> DEPENDENCY
  const RANK: Record<string, number> = {
    PROJECT: 0,
    PACKAGE: 1,
    MODULE: 2,
    FILE: 3,
    CLASS: 4,
    INTERFACE: 4,
    METHOD: 5,
    FUNCTION: 6,
    API: 7,
    DEPENDENCY: 8,
  }

  Object.values(clusters).forEach((cnodes) => {
    cnodes.sort((a, b) => {
      const rankA = RANK[(a.node_type || '').toUpperCase()] ?? 9
      const rankB = RANK[(b.node_type || '').toUpperCase()] ?? 9
      if (rankA !== rankB) return rankA - rankB
      return (a.label || '').localeCompare(b.label || '')
    })
  })

  // Order clusters: Project Overview first, then source files, then Modules/Packages, then External Dependencies
  const sortedClusters = Object.entries(clusters).sort(([aName], [bName]) => {
    const score = (name: string) => {
      if (name === 'Project Overview') return 0
      if (name.includes('.')) return 1
      if (name === 'Modules & Packages') return 2
      if (name === 'External Dependencies') return 4
      return 3
    }
    return score(aName) - score(bName) || aName.localeCompare(bName)
  })

  const NODE_WIDTH = 280
  const NODE_HEIGHT = 80
  const NODE_GAP_X = 24
  const NODE_GAP_Y = 20
  const CLUSTER_PADDING = 30
  const CLUSTER_GAP_X = 80
  const CLUSTER_GAP_Y = 100
  const MAX_ROW_WIDTH = 1800

  const positions: Record<string, { x: number; y: number }> = {}

  let currentX = 60
  let currentY = 60
  let rowClusters: string[] = []
  let rowMaxHeight = 0

  sortedClusters.forEach(([cname, cnodes]) => {
    // 2 columns inside dense clusters (> 6 nodes)
    const cols = cnodes.length > 6 ? 2 : 1
    const rowsInCluster = Math.ceil(cnodes.length / cols)
    const cWidth = cols * NODE_WIDTH + (cols - 1) * NODE_GAP_X + 2 * CLUSTER_PADDING
    const cHeight = rowsInCluster * NODE_HEIGHT + (rowsInCluster - 1) * NODE_GAP_Y + 2 * CLUSTER_PADDING

    // If adding this cluster exceeds row limit, advance to next row cleanly
    if (rowClusters.length > 0 && (currentX + cWidth > MAX_ROW_WIDTH || rowClusters.length >= 3)) {
      currentY += rowMaxHeight + CLUSTER_GAP_Y
      currentX = 60
      rowMaxHeight = 0
      rowClusters = []
    }

    // Place each node with guaranteed collision-free non-overlapping bounds
    cnodes.forEach((node, idx) => {
      const colIdx = idx % cols
      const rowIdx = Math.floor(idx / cols)
      positions[node.id] = {
        x: currentX + CLUSTER_PADDING + colIdx * (NODE_WIDTH + NODE_GAP_X),
        y: currentY + CLUSTER_PADDING + rowIdx * (NODE_HEIGHT + NODE_GAP_Y),
      }
    })

    if (cHeight > rowMaxHeight) {
      rowMaxHeight = cHeight
    }

    rowClusters.push(cname)
    currentX += cWidth + CLUSTER_GAP_X
  })

  return positions
}

/**
 * 3. Categorical Tiered Layout
 * Concentric architectural tiers: Modules -> Files -> Classes -> Functions -> Dependencies
 */
export function computeTieredLayout(
  nodes: GraphLayoutNode[],
  _edges: GraphLayoutEdge[]
): Record<string, { x: number; y: number }> {
  if (nodes.length === 0) return {}

  const tiers: Record<number, GraphLayoutNode[]> = {
    0: [], // Modules / Directories / Packages
    1: [], // Files
    2: [], // Classes / Interfaces
    3: [], // Functions / Methods
    4: [], // APIs / Dependencies
  }

  nodes.forEach((n) => {
    const t = (n.node_type || '').toUpperCase()
    if (t === 'MODULE' || t === 'PACKAGE' || t === 'DIRECTORY' || t === 'PROJECT') {
      tiers[0].push(n)
    } else if (t === 'FILE') {
      tiers[1].push(n)
    } else if (t === 'CLASS' || t === 'INTERFACE') {
      tiers[2].push(n)
    } else if (t === 'FUNCTION' || t === 'METHOD') {
      tiers[3].push(n)
    } else {
      tiers[4].push(n)
    }
  })

  const TIER_X_STEP = 360
  const NODE_Y_STEP = 95
  const positions: Record<string, { x: number; y: number }> = {}

  Object.entries(tiers).forEach(([tierIndexStr, tierNodes]) => {
    const tierIdx = parseInt(tierIndexStr, 10)
    const count = tierNodes.length
    const startY = -(count * NODE_Y_STEP) / 2 + 350

    tierNodes.forEach((node, idx) => {
      positions[node.id] = {
        x: tierIdx * TIER_X_STEP + 80,
        y: startY + idx * NODE_Y_STEP,
      }
    })
  })

  return positions
}

/**
 * 4. Call-Depth Subgraph Extractor
 * Extracts nodes and edges reachable within `depth` hops from a root function
 */
export function extractCallDepthSubgraph(
  rootId: string,
  depth: number, // 1, 2, 3, or Infinity
  rawNodes: GraphLayoutNode[],
  rawEdges: GraphLayoutEdge[],
  directionMode: 'both' | 'callers' | 'callees' = 'both'
): {
  filteredNodes: GraphLayoutNode[]
  filteredEdges: GraphLayoutEdge[]
  reachedDepths: Record<string, number>
} {
  const nodeMap = new Map<string, GraphLayoutNode>()
  rawNodes.forEach((n) => nodeMap.set(String(n.id), n))

  const outgoing = new Map<string, string[]>()
  const incoming = new Map<string, string[]>()

  rawEdges.forEach((e) => {
    const s = String(e.source_id || e.source || '')
    const t = String(e.target_id || e.target || '')
    if (!outgoing.has(s)) outgoing.set(s, [])
    outgoing.get(s)!.push(t)

    if (!incoming.has(t)) incoming.set(t, [])
    incoming.get(t)!.push(s)
  })

  const reachedDepths: Record<string, number> = { [rootId]: 0 }
  const visited = new Set<string>([rootId])
  const queue: { id: string; d: number }[] = [{ id: rootId, d: 0 }]

  let head = 0
  while (head < queue.length) {
    const { id, d } = queue[head++]
    if (d >= depth) continue

    // Callee exploration (outgoing calls)
    if (directionMode === 'both' || directionMode === 'callees') {
      for (const target of outgoing.get(id) || []) {
        if (!visited.has(target)) {
          visited.add(target)
          reachedDepths[target] = d + 1
          queue.push({ id: target, d: d + 1 })
        }
      }
    }

    // Caller exploration (incoming calls)
    if (directionMode === 'both' || directionMode === 'callers') {
      for (const source of incoming.get(id) || []) {
        if (!visited.has(source)) {
          visited.add(source)
          reachedDepths[source] = d + 1
          queue.push({ id: source, d: d + 1 })
        }
      }
    }
  }

  // Filter nodes & edges
  const filteredNodes = rawNodes.filter((n) => visited.has(String(n.id)))
  const filteredEdges = rawEdges.filter((e) => {
    const s = String(e.source_id || e.source || '')
    const t = String(e.target_id || e.target || '')
    return visited.has(s) && visited.has(t)
  })

  return { filteredNodes, filteredEdges, reachedDepths }
}

/**
 * Export graph as formatted JSON download
 */
export function exportGraphAsJSON(nodes: any[], edges: any[], projectName = 'project') {
  const data = {
    exportedAt: new Date().toISOString(),
    project: projectName,
    nodeCount: nodes.length,
    edgeCount: edges.length,
    nodes: nodes.map((n) => ({
      id: n.id,
      label: n.data?.label || n.label,
      type: n.data?.nodeType || n.node_type || n.type,
      file: n.data?.file || n.file_path,
      line: n.data?.lineStart || n.line_start,
      position: n.position,
    })),
    edges: edges.map((e) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      type: e.label || e.relationship_type,
    })),
  }

  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `${projectName.toLowerCase().replace(/\s+/g, '_')}_graph.json`
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}
