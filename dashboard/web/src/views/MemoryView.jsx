import React, { useMemo, useState } from 'react';
import {
  Clock,
  GitBranch,
  Network,
  Search,
  ChevronRight,
  ChevronDown,
  Check,
  Trash2,
  User,
  FolderKanban,
  Building2,
  MapPin,
  FileText,
} from 'lucide-react';
import { Card, Badge, Button, SubTabs, EmptyState } from '../components/ui';

const KIND_ICON = {
  人物: User,
  项目: FolderKanban,
  组织: Building2,
  地点: MapPin,
};

const NODE_COLORS = {
  scope: '#10b981',
  人物: '#0ea5e9',
  项目: '#8b5cf6',
  组织: '#f59e0b',
  地点: '#ec4899',
  note: '#64748b',
};

/** Deterministic lightweight force layout (zero external libs, offline WKWebView 60fps). */
function computeGraphLayout(entities, notes, relations, links, scopeLabel) {
  const nodes = [];
  const edges = [];
  const nodeMap = new Map();

  const rootId = 'scope:root';
  const root = { id: rootId, label: scopeLabel || '个人', type: 'scope', r: 16, x: 340, y: 210 };
  nodes.push(root);
  nodeMap.set(rootId, root);

  const cappedEntities = (entities || []).slice(0, 35);
  const cappedNotes = (notes || []).slice(0, 44);

  cappedEntities.forEach((e, idx) => {
    const angle = (idx / Math.max(1, cappedEntities.length)) * Math.PI * 2;
    const n = {
      id: `ent:${e.id}`,
      raw: e,
      label: e.name,
      type: e.kind || '人物',
      r: 12,
      x: 340 + Math.cos(angle) * 125,
      y: 210 + Math.sin(angle) * 105,
    };
    nodes.push(n);
    nodeMap.set(n.id, n);
    edges.push({ source: rootId, target: n.id, kind: e.kind });
  });

  const linkedNoteIds = new Set();
  for (const lk of links || []) {
    const eId = `ent:${lk.entity_id}`;
    const nId = `note:${lk.note_id}`;
    if (nodeMap.has(eId)) {
      linkedNoteIds.add(lk.note_id);
      edges.push({ source: eId, target: nId, kind: lk.role || 'link' });
    }
  }

  cappedNotes.forEach((nt, idx) => {
    const angle = (idx / Math.max(1, cappedNotes.length)) * Math.PI * 2 + 0.3;
    const n = {
      id: `note:${nt.id}`,
      raw: nt,
      label: nt.title.length > 10 ? `${nt.title.slice(0, 10)}…` : nt.title,
      type: 'note',
      r: 8,
      x: 340 + Math.cos(angle) * 190,
      y: 210 + Math.sin(angle) * 155,
    };
    nodes.push(n);
    nodeMap.set(n.id, n);
    if (!linkedNoteIds.has(nt.id)) {
      edges.push({ source: rootId, target: n.id, kind: nt.kind });
    }
  });

  for (const rel of relations || []) {
    const a = `ent:${rel.from_id}`;
    const b = `ent:${rel.to_id}`;
    if (nodeMap.has(a) && nodeMap.has(b)) {
      edges.push({ source: a, target: b, kind: rel.kind || '关联', strong: true });
    }
  }

  const validEdges = edges.filter((e) => nodeMap.has(e.source) && nodeMap.has(e.target));

  // Run 40 lightweight spring-repulsion iterations
  for (let iter = 0; iter < 40; iter++) {
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      if (a.id === rootId) continue;
      let fx = (340 - a.x) * 0.015;
      let fy = (210 - a.y) * 0.015;
      for (let j = 0; j < nodes.length; j++) {
        if (i === j) continue;
        const b = nodes[j];
        const dx = a.x - b.x;
        const dy = a.y - b.y;
        const distSq = dx * dx + dy * dy + 25;
        const rep = 900 / distSq;
        fx += (dx / Math.sqrt(distSq)) * rep;
        fy += (dy / Math.sqrt(distSq)) * rep;
      }
      a.vx = (a.vx || 0) * 0.6 + fx;
      a.vy = (a.vy || 0) * 0.6 + fy;
    }
    for (const e of validEdges) {
      const a = nodeMap.get(e.source);
      const b = nodeMap.get(e.target);
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const dist = Math.sqrt(dx * dx + dy * dy) || 1;
      const targetLen = e.strong ? 78 : a.id === rootId ? 110 : 68;
      const force = (dist - targetLen) * 0.06;
      const fx = (dx / dist) * force;
      const fy = (dy / dist) * force;
      if (a.id !== rootId) {
        a.vx += fx;
        a.vy += fy;
      }
      if (b.id !== rootId) {
        b.vx -= fx;
        b.vy -= fy;
      }
    }
    for (const n of nodes) {
      if (n.id === rootId) continue;
      n.x = Math.max(36, Math.min(644, n.x + (n.vx || 0) * 0.28));
      n.y = Math.max(32, Math.min(388, n.y + (n.vy || 0) * 0.28));
    }
  }
  return { nodes, edges: validEdges };
}

export default function MemoryView({ data, scope, onAskConfirm }) {
  const m = data.memory;
  const [mode, setMode] = useState('timeline');
  const [query, setQuery] = useState('');
  const [kindFilter, setKindFilter] = useState('全部');
  const [collapsed, setCollapsed] = useState({});
  const [selectedNode, setSelectedNode] = useState(null);

  const q = query.trim().toLowerCase();

  const timelineItems = useMemo(() => {
    if (!m) return [];
    const list = [];
    for (const n of m.notes || []) {
      list.push({
        uid: `note-${n.id}`,
        date: n.date || '—',
        sortKey: n.confirmed || n.born || 0,
        type: 'active',
        kind: n.kind,
        title: n.title,
        body: n.body,
        raw: n,
      });
    }
    for (const s of m.superseded || []) {
      list.push({
        uid: `old-${s.id}`,
        date: s.valid_to || s.valid_from || '—',
        sortKey: 0,
        type: 'superseded',
        kind: `${s.kind} · 旧值`,
        title: s.title,
        body: `${s.body}（生效期 ${s.valid_from} → ${s.valid_to}）`,
        raw: s,
      });
    }
    for (const ep of m.episodes || []) {
      list.push({
        uid: `ep-${ep.day}`,
        date: ep.day,
        sortKey: ep.end_ts || 0,
        type: 'episode',
        kind: '情景摘要',
        title: ep.topics,
        body: ep.summary,
        raw: ep,
      });
    }
    return list
      .filter((it) => {
        if (kindFilter !== '全部' && !it.kind.includes(kindFilter)) return false;
        if (q && !`${it.title} ${it.body} ${it.kind} ${it.date}`.toLowerCase().includes(q)) return false;
        return true;
      })
      .sort((a, b) => (b.date > a.date ? 1 : b.date < a.date ? -1 : b.sortKey - a.sortKey));
  }, [m, q, kindFilter]);

  const treeGroups = useMemo(() => {
    if (!m) return { byKind: {}, orphanNotes: [] };
    const noteById = new Map((m.notes || []).map((n) => [n.id, n]));
    const entNotes = new Map();
    const linked = new Set();
    for (const lk of m.links || []) {
      const note = noteById.get(lk.note_id);
      if (!note) continue;
      linked.add(lk.note_id);
      if (!entNotes.has(lk.entity_id)) entNotes.set(lk.entity_id, []);
      entNotes.get(lk.entity_id).push(note);
    }
    const byKind = { 人物: [], 项目: [], 组织: [], 地点: [] };
    for (const e of m.entities || []) {
      const matchEnt = !q || `${e.name} ${e.aliases?.join(' ')} ${e.relation}`.toLowerCase().includes(q);
      const children = (entNotes.get(e.id) || []).filter(
        (n) => !q || `${n.title} ${n.body}`.toLowerCase().includes(q)
      );
      if (!matchEnt && children.length === 0) continue;
      (byKind[e.kind] || (byKind[e.kind] = [])).push({ entity: e, notes: children });
    }
    const orphanNotes = (m.notes || []).filter(
      (n) => !linked.has(n.id) && (!q || `${n.title} ${n.body} ${n.kind}`.toLowerCase().includes(q))
    );
    return { byKind, orphanNotes };
  }, [m, q]);

  const graph = useMemo(() => {
    if (!m) return { nodes: [], edges: [] };
    return computeGraphLayout(m.entities, m.notes, m.relations, m.links, scope);
  }, [m, scope]);

  if (!m) {
    return <Card title="记忆与图谱"><EmptyState text="记忆插件数据暂不可用。" /></Card>;
  }

  const toggleNode = (k) => setCollapsed((prev) => ({ ...prev, [k]: !prev[k] }));

  return (
    <div className="space-y-4">
      {/* Staging Candidates (Nightly Consolidation) */}
      {(m.candidates || []).length > 0 && (
        <Card
          title="待确认候选 · 夜间巩固"
          badge={<Badge tone="amber">{m.candidates.length} 条待审</Badge>}
          subtitle="仅本人确认后才会正式写入长期记忆并参与检索；14 天未确认自动过期。"
        >
          <div className="space-y-2.5">
            {m.candidates.map((c) => (
              <div
                key={c.id}
                className="p-3.5 rounded-xl border border-amber-200/70 dark:border-amber-900/50 bg-amber-50/40 dark:bg-amber-950/20 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <Badge tone="amber">#{c.id} {c.kind}</Badge>
                    <span className="text-[11px] text-zinc-400">{c.date}</span>
                  </div>
                  <div className="text-xs font-semibold text-zinc-900 dark:text-zinc-100 mt-1">{c.title}</div>
                  <p className="text-xs text-zinc-600 dark:text-zinc-300 mt-0.5">{c.body}</p>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <Button
                    variant="primary"
                    size="xs"
                    onClick={() =>
                      onAskConfirm({
                        title: `确认加入候选 #${c.id}？`,
                        impact: '确认后该条将正式进入长期记忆并生成本地 ONNX 向量参与检索。',
                        action: `记忆·确认候选#${c.id}`,
                      })
                    }
                  >
                    <Check className="w-3 h-3" /> 确认加入
                  </Button>
                  <Button
                    variant="danger"
                    size="xs"
                    onClick={() =>
                      onAskConfirm({
                        title: `忽略候选 #${c.id}？`,
                        impact: '将直接移除该候选条目。',
                        action: `记忆·忽略候选#${c.id}`,
                        danger: true,
                      })
                    }
                  >
                    忽略
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}

      {/* Toolbar: 3-View Switcher + Search */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <SubTabs
          active={mode}
          onChange={setMode}
          tabs={[
            { id: 'timeline', label: '时间线', icon: <Clock className="w-3.5 h-3.5" />, count: timelineItems.length },
            { id: 'tree', label: '思维树', icon: <GitBranch className="w-3.5 h-3.5" />, count: (m.entities || []).length },
            { id: 'graph', label: '关系图谱', icon: <Network className="w-3.5 h-3.5" />, count: graph.nodes.length },
          ]}
        />
        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-zinc-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="筛选记忆、实体或日期..."
              className="pl-8 pr-3 py-1.5 text-xs rounded-xl bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-700 text-zinc-800 dark:text-zinc-100 w-52 focus:outline-none focus:ring-2 focus:ring-emerald-500/30"
            />
          </div>
          <Badge tone={m.vec ? 'emerald' : 'neutral'}>{m.vec ? 'ONNX 混合检索' : 'FTS5 文本'}</Badge>
        </div>
      </div>

      {/* VIEW 1: OpenMemory-style Timeline */}
      {mode === 'timeline' && (
        <Card
          title="记忆时间线 · OpenMemory 视图"
          subtitle="按日期串联生效记忆、双时态更正旧值与每日情景摘要。"
          action={
            <div className="flex gap-1 flex-wrap">
              {['全部', '决定', '待办', '偏好', '人物事实', '情景摘要'].map((k) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setKindFilter(k)}
                  className={`px-2 py-0.5 rounded-lg text-[11px] cursor-pointer transition-colors ${
                    kindFilter === k
                      ? 'bg-emerald-600 text-white'
                      : 'bg-zinc-100 dark:bg-zinc-800 text-zinc-600 dark:text-zinc-400 hover:bg-zinc-200 dark:hover:bg-zinc-700'
                  }`}
                >
                  {k}
                </button>
              ))}
            </div>
          }
        >
          {timelineItems.length === 0 ? (
            <EmptyState text="当前筛选条件下暂无记忆或情景记录。" />
          ) : (
            <div className="relative pl-5 space-y-4 before:content-[''] before:absolute before:left-[7px] before:top-2 before:bottom-2 before:w-0.5 before:bg-zinc-200 dark:before:bg-zinc-800">
              {timelineItems.map((it) => (
                <div key={it.uid} className="relative">
                  <span
                    className={`absolute -left-5 top-1.5 w-3.5 h-3.5 rounded-full ring-4 ring-white dark:ring-zinc-900 ${
                      it.type === 'episode'
                        ? 'bg-sky-500'
                        : it.type === 'superseded'
                          ? 'bg-zinc-400'
                          : 'bg-emerald-500'
                    }`}
                  />
                  <div className="p-3.5 rounded-xl border border-zinc-200/80 dark:border-zinc-800 bg-zinc-50/50 dark:bg-zinc-950/30">
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <div className="flex items-center gap-2">
                        <span className="text-[11px] font-mono text-zinc-500">{it.date}</span>
                        <Badge tone={it.type === 'episode' ? 'sky' : it.type === 'superseded' ? 'neutral' : 'emerald'}>
                          {it.kind}
                        </Badge>
                        {it.type === 'active' && it.raw.version > 1 && (
                          <Badge tone="violet">v{it.raw.version}</Badge>
                        )}
                        {it.type === 'active' && it.raw.stage > 0 && (
                          <Badge tone="amber">冷分层 S{it.raw.stage}</Badge>
                        )}
                      </div>
                      {it.type === 'active' && (
                        <Button
                          variant="danger"
                          size="xs"
                          onClick={() =>
                            onAskConfirm({
                              title: `忘掉记忆 #${it.raw.id}「${it.title}」？`,
                              impact: '停止召回本条记忆及历史版本，并记录于独立撤回账本（永不复活）。',
                              action: `记忆·忘掉#${it.raw.id}`,
                              danger: true,
                            })
                          }
                        >
                          <Trash2 className="w-3 h-3" /> 忘掉
                        </Button>
                      )}
                    </div>
                    <h3 className="text-xs font-semibold text-zinc-900 dark:text-zinc-100 mt-1.5">{it.title}</h3>
                    <p className="text-xs text-zinc-600 dark:text-zinc-300 mt-1 leading-relaxed">{it.body}</p>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      )}

      {/* VIEW 2: Hierarchical Mind-Tree Outline */}
      {mode === 'tree' && (
        <Card
          title={`思维树大纲 · ${scope}`}
          subtitle="按「范围 → 实体分类 → 实体档案 → 关联记忆」层级展开，支持按实体直接撤回。"
        >
          <div className="space-y-3">
            {Object.entries(treeGroups.byKind).map(([kind, items]) => {
              const Icon = KIND_ICON[kind] || FileText;
              const isClosed = collapsed[`kind:${kind}`];
              return (
                <div key={kind} className="rounded-xl border border-zinc-200/80 dark:border-zinc-800 overflow-hidden">
                  <button
                    type="button"
                    onClick={() => toggleNode(`kind:${kind}`)}
                    className="w-full px-3.5 py-2.5 bg-zinc-50/90 dark:bg-zinc-800/60 flex items-center justify-between text-xs font-semibold text-zinc-800 dark:text-zinc-200 cursor-pointer"
                  >
                    <span className="flex items-center gap-2">
                      {isClosed ? <ChevronRight className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                      <Icon className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
                      {kind}
                    </span>
                    <Badge tone="neutral">{items.length} 个实体</Badge>
                  </button>
                  {!isClosed && (
                    <div className="p-3 space-y-2">
                      {items.length === 0 ? (
                        <p className="text-[11px] text-zinc-400 pl-2">暂无「{kind}」档案。</p>
                      ) : (
                        items.map(({ entity: e, notes: enotes }) => (
                          <div
                            key={e.id}
                            className="pl-3 border-l-2 border-emerald-400/50 dark:border-emerald-700/60 space-y-1.5"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <div className="text-xs font-medium text-zinc-900 dark:text-zinc-100">
                                {e.name}
                                {e.qualifier ? `（${e.qualifier}）` : ''}
                                {e.relation && (
                                  <span className="ml-2 text-[11px] text-zinc-400">· {e.relation}</span>
                                )}
                                {e.aliases?.length > 0 && (
                                  <span className="ml-2 text-[11px] text-zinc-400">
                                    别名：{e.aliases.join('、')}
                                  </span>
                                )}
                              </div>
                              <Button
                                variant="danger"
                                size="xs"
                                onClick={() =>
                                  onAskConfirm({
                                    title: `忘掉实体「${e.name}」？`,
                                    impact: '将停止召回该实体及名下关联记忆，恢复旧备份也不再复活。',
                                    action: `记忆·忘掉实体#${e.id}`,
                                    danger: true,
                                  })
                                }
                              >
                                忘掉实体
                              </Button>
                            </div>
                            {enotes.map((n) => (
                              <div
                                key={n.id}
                                className="ml-2 px-2.5 py-1.5 rounded-lg bg-zinc-50 dark:bg-zinc-950/40 text-xs flex items-center justify-between gap-2"
                              >
                                <span className="text-zinc-700 dark:text-zinc-300 truncate">
                                  <b>{n.title}</b>：{n.body}
                                </span>
                                <span className="text-[10px] text-zinc-400 shrink-0">{n.kind}</span>
                              </div>
                            ))}
                          </div>
                        ))
                      )}
                    </div>
                  )}
                </div>
              );
            })}

            {/* Unlinked / Direct Scope Notes */}
            <div className="rounded-xl border border-zinc-200/80 dark:border-zinc-800 p-3.5">
              <div className="text-xs font-semibold text-zinc-800 dark:text-zinc-200 mb-2 flex items-center justify-between">
                <span>未绑定实体的直接记忆</span>
                <Badge tone="neutral">{treeGroups.orphanNotes.length} 条</Badge>
              </div>
              {treeGroups.orphanNotes.length === 0 ? (
                <p className="text-[11px] text-zinc-400">暂无。</p>
              ) : (
                <div className="space-y-1.5">
                  {treeGroups.orphanNotes.map((n) => (
                    <div
                      key={n.id}
                      className="px-3 py-2 rounded-lg bg-zinc-50 dark:bg-zinc-950/40 text-xs flex items-center justify-between gap-2"
                    >
                      <div className="min-w-0">
                        <span className="font-medium text-zinc-900 dark:text-zinc-100">{n.title}</span>
                        <span className="text-zinc-500 dark:text-zinc-400 ml-2">{n.body}</span>
                      </div>
                      <Badge tone="neutral">{n.kind}</Badge>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </Card>
      )}

      {/* VIEW 3: Obsidian-style Interactive SVG Graph View */}
      {mode === 'graph' && (
        <Card
          title="知识与人脉图谱 · Obsidian 视图"
          subtitle="纯离线 SVG 力导向布局（上限 80 节点），点击任意节点查看详情。"
          action={
            <div className="flex items-center gap-2 text-[11px] text-zinc-500">
              {Object.entries(NODE_COLORS).map(([k, col]) => (
                <span key={k} className="inline-flex items-center gap-1">
                  <span className="w-2.5 h-2.5 rounded-full" style={{ background: col }} />
                  {k === 'scope' ? '范围' : k === 'note' ? '记忆' : k}
                </span>
              ))}
            </div>
          }
        >
          <div className="grid grid-cols-1 lg:grid-cols-[1fr_260px] gap-4 items-start">
            <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-zinc-50/70 dark:bg-zinc-950/70 overflow-hidden">
              <svg viewBox="0 0 680 420" className="w-full h-[380px] select-none">
                {graph.edges.map((e, i) => {
                  const a = graph.nodes.find((n) => n.id === e.source);
                  const b = graph.nodes.find((n) => n.id === e.target);
                  if (!a || !b) return null;
                  const hi = selectedNode && (selectedNode.id === a.id || selectedNode.id === b.id);
                  return (
                    <line
                      key={i}
                      x1={a.x}
                      y1={a.y}
                      x2={b.x}
                      y2={b.y}
                      stroke={hi ? '#10b981' : '#94a3b8'}
                      strokeOpacity={hi ? 0.85 : 0.28}
                      strokeWidth={hi || e.strong ? 1.8 : 1}
                    />
                  );
                })}
                {graph.nodes.map((n) => {
                  const isSel = selectedNode?.id === n.id;
                  const fill = NODE_COLORS[n.type] || '#64748b';
                  return (
                    <g
                      key={n.id}
                      transform={`translate(${n.x}, ${n.y})`}
                      onClick={() => setSelectedNode(n)}
                      className="cursor-pointer"
                    >
                      <circle
                        r={isSel ? n.r + 3 : n.r}
                        fill={fill}
                        stroke={isSel ? '#0f172a' : '#ffffff'}
                        strokeWidth={isSel ? 2.5 : 1.5}
                      />
                      <text
                        y={n.r + 13}
                        textAnchor="middle"
                        fontSize="10"
                        fill="currentColor"
                        className="text-zinc-700 dark:text-zinc-300 pointer-events-none"
                      >
                        {n.label}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>

            <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-3.5 text-xs space-y-2">
              <div className="font-semibold text-zinc-900 dark:text-zinc-100">节点检视</div>
              {!selectedNode ? (
                <p className="text-zinc-500 dark:text-zinc-400 leading-relaxed">
                  点击左侧任意圆形节点，查看实体档案、别名或记忆正文。
                </p>
              ) : selectedNode.type === 'scope' ? (
                <p className="text-zinc-600 dark:text-zinc-300">
                  当前范围根节点「{selectedNode.label}」，共挂载 {(m.entities || []).length} 个实体与 {(m.notes || []).length} 条生效记忆。
                </p>
              ) : selectedNode.type === 'note' ? (
                <div className="space-y-1.5">
                  <Badge tone="emerald">#{selectedNode.raw.id} {selectedNode.raw.kind}</Badge>
                  <div className="font-semibold text-zinc-900 dark:text-zinc-100">{selectedNode.raw.title}</div>
                  <p className="text-zinc-600 dark:text-zinc-300 leading-relaxed">{selectedNode.raw.body}</p>
                  <p className="text-[11px] text-zinc-400">
                    {selectedNode.raw.date} · 命中 {selectedNode.raw.hits} 次 · v{selectedNode.raw.version}
                  </p>
                </div>
              ) : (
                <div className="space-y-1.5">
                  <Badge tone="sky">#{selectedNode.raw.id} {selectedNode.raw.kind}</Badge>
                  <div className="font-semibold text-zinc-900 dark:text-zinc-100">
                    {selectedNode.raw.name}
                    {selectedNode.raw.qualifier ? `（${selectedNode.raw.qualifier}）` : ''}
                  </div>
                  <p className="text-zinc-500">关系：{selectedNode.raw.relation || '未标注'}</p>
                  <p className="text-zinc-500">别名：{selectedNode.raw.aliases?.join('、') || '无'}</p>
                  <p className="text-zinc-500">关联记忆：{selectedNode.raw.count} 条</p>
                </div>
              )}
            </div>
          </div>
        </Card>
      )}
    </div>
  );
}
