import React, { useEffect, useState } from 'react';
import { Activity, UserCheck, Pencil, Save, X, Sparkles } from 'lucide-react';
import { Card, Badge, Button, SubTabs, EmptyState } from '../components/ui';
import { formatStamp } from '../bridge';

function MoodChart({ mood }) {
  if (!mood || mood.length < 5) return null;
  const colors = ['#10b981', '#f59e0b', '#8b5cf6', '#0ea5e9'];
  const labels = ['活跃', '亲切', '耐心', '专注'];
  const x = [36, 92, 148, 252, 420];
  const y = (v) => 12 + (100 - v) * 1.45;
  return (
    <Card title="表达趋势" badge={<Badge tone="neutral">模拟 · 未来 24 小时</Badge>} subtitle="假设没有新互动，每 3 小时影响减半，24 小时后回到基线。">
      <div className="flex flex-wrap gap-4 mb-3 text-xs">
        {labels.map((t, i) => (
          <span key={t} className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full" style={{ background: colors[i] }} />
            <span className="text-zinc-600 dark:text-zinc-400">{t}</span>
            <b className="text-zinc-900 dark:text-zinc-100">{mood[0][i]}</b>
          </span>
        ))}
      </div>
      <svg viewBox="0 0 450 150" className="w-full h-36">
        {[100, 80, 60, 40].map((v) => (
          <g key={v}>
            <text x="6" y={y(v) + 4} fontSize="10" fill="#94a3b8">{v}</text>
            <path d={`M36 ${y(v)} H428`} stroke="#cbd5e1" strokeOpacity="0.4" strokeDasharray="3 3" />
          </g>
        ))}
        {['现在', '3h', '6h', '12h', '24h'].map((lbl, j) => (
          <text key={lbl} x={x[j]} y="142" textAnchor="middle" fontSize="10" fill="#94a3b8">{lbl}</text>
        ))}
        {colors.map((c, i) => (
          <g key={c}>
            <polyline
              fill="none"
              stroke={c}
              strokeWidth="2"
              strokeDasharray="5 3"
              points={x.map((xx, j) => `${xx},${y(mood[j][i])}`).join(' ')}
            />
            {x.map((xx, j) => (
              <circle key={j} cx={xx} cy={y(mood[j][i])} r="3" fill={c} />
            ))}
          </g>
        ))}
      </svg>
    </Card>
  );
}

export default function InteractionsView({ data, scope, onAskConfirm, onSaveUserProfile }) {
  const [sub, setSub] = useState('portrait');
  const p = data.portrait;
  const up = data.user_profile;
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(null);

  useEffect(() => {
    if (up && !editing) {
      setDraft({
        ...up,
        interestsText: (up.interests || []).join('、'),
        metrics: (up.metrics || []).map((m) => ({ ...m })),
      });
    }
  }, [up, editing]);

  const startEdit = () => {
    const base = up || {
      nickname: '本人',
      tagline: '',
      appearance: '',
      interests: [],
      preferences: '',
      notes: '',
      metrics: [],
    };
    setDraft({
      ...base,
      interestsText: (base.interests || []).join('、'),
      metrics: (base.metrics || []).map((m) => ({ ...m })),
    });
    setEditing(true);
  };

  const commitEdit = () => {
    if (!draft || !onSaveUserProfile) return;
    onSaveUserProfile({
      nickname: draft.nickname,
      tagline: draft.tagline,
      appearance: draft.appearance,
      interests: draft.interestsText,
      preferences: draft.preferences,
      notes: draft.notes,
      metrics: draft.metrics,
    });
    setEditing(false);
  };

  const axes = p ? Object.keys(p.values || {}) : [];
  const [topic, setTopic] = useState(p?.topics?.[0] || '');
  const [axis, setAxis] = useState(axes[0] || '');
  const [val, setVal] = useState(p?.values?.[axes[0]]?.[0] || '');

  const currentTopic = topic || p?.topics?.[0] || '';
  const currentAxis = axis || axes[0] || '';
  const axisOptions = p?.values?.[currentAxis] || [];
  const currentVal = axisOptions.includes(val) ? val : axisOptions[0] || '';

  const activeProfile = editing && draft ? draft : up;
  const metrics = activeProfile?.metrics || [];
  const leftMetrics = metrics.filter((m) => m.group !== 'right');
  const rightMetrics = metrics.filter((m) => m.group === 'right');

  return (
    <div className="space-y-4">
      <SubTabs
        active={sub}
        onChange={setSub}
        tabs={[
          { id: 'portrait', label: '她眼中的我', icon: <UserCheck className="w-3.5 h-3.5" /> },
          { id: 'interactions', label: '互动与试调', icon: <Activity className="w-3.5 h-3.5" />, count: data.signals?.length || 0 },
        ]}
      />

      {sub === 'interactions' ? (
        <div className="space-y-4">
          <MoodChart mood={data.mood} />

          <Card title={`反思试调 · ${scope}`} subtitle={data.paused || !data.modules?.每日反思 ? '已暂停应用，原期限继续计算。' : ''}>
            {!data.trials?.length ? (
              <EmptyState text="暂无进行中的反思试调。" />
            ) : (
              <div className="space-y-2.5">
                {data.trials.map((t) => (
                  <div key={t.last} className="p-3 rounded-xl border border-zinc-200/80 dark:border-zinc-800 flex items-center justify-between gap-3">
                    <div>
                      <div className="text-xs font-semibold text-zinc-900 dark:text-zinc-100">{t.task} · {t.method}</div>
                      <div className="text-[11px] text-zinc-400 mt-0.5">{formatStamp(t.start)} 至 {formatStamp(t.until)}</div>
                    </div>
                    <Button
                      variant="danger"
                      size="xs"
                      onClick={() =>
                        onAskConfirm({
                          title: `结束试调 #${t.last}？`,
                          impact: '停止应用这项试调，保留原反馈。',
                          action: `撤回试调#${t.last}`,
                          danger: true,
                        })
                      }
                    >
                      结束试调
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card title="每周校准与每日反思">
            {!(data.audit?.length || data.journal?.length) ? (
              <EmptyState text="还没有可以核对的记录。" />
            ) : (
              <div className="space-y-2.5">
                {[...(data.audit || []), ...(data.journal || [])].map((t, idx) => (
                  <div key={idx} className="p-3 rounded-xl border border-zinc-200/70 dark:border-zinc-800 space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <Badge tone="neutral">{(t.kind || '周校准')} · {t.day || t.date}</Badge>
                      {!t.kind && (
                        <Button
                          variant="danger"
                          size="xs"
                          onClick={() =>
                            onAskConfirm({
                              title: '撤回每周校准？',
                              impact: '只移除当前范围的校准建议。',
                              action: '撤回每周校准',
                              danger: true,
                            })
                          }
                        >
                          撤回校准
                        </Button>
                      )}
                    </div>
                    <p className="text-xs text-zinc-700 dark:text-zinc-300 leading-relaxed">{t.body}</p>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <Card title="反思依据">
              {!data.evidence?.length ? (
                <EmptyState text="近 30 天暂无可核对的做法与反馈。" />
              ) : (
                <div className="divide-y divide-zinc-100 dark:divide-zinc-800 text-xs">
                  {data.evidence.map((t) => (
                    <div key={t.id} className="py-2 flex items-center justify-between gap-2">
                      <span className="text-zinc-700 dark:text-zinc-300 truncate">
                        #{t.id} {formatStamp(t.at)} · {t.task} · {t.method} ({t.outcome || '未确认'})
                      </span>
                      <Button
                        variant="danger"
                        size="xs"
                        onClick={() =>
                          onAskConfirm({
                            title: `撤回反思依据 #${t.id}？`,
                            impact: '一并撤回关联的标记、反思、试调与本范围周校准。',
                            action: `撤回反思依据#${t.id}`,
                            danger: true,
                          })
                        }
                      >
                        撤回
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card title="互动标记" subtitle="依次为活跃、亲切、耐心、专注增量。">
              {!data.signals?.length ? (
                <EmptyState text="近 30 天暂无标记。" />
              ) : (
                <div className="divide-y divide-zinc-100 dark:divide-zinc-800 text-xs">
                  {data.signals.map((s) => (
                    <div key={s.id} className="py-2 flex items-center justify-between gap-2">
                      <span className="text-zinc-700 dark:text-zinc-300 truncate">
                        #{s.id} {formatStamp(s.at)} · {s.tag} · {s.delta}
                      </span>
                      <Button
                        variant="danger"
                        size="xs"
                        onClick={() =>
                          onAskConfirm({
                            title: `撤回互动标记 #${s.id}？`,
                            impact: '同时移除由它产生的依据、试调及关联反思。',
                            action: `撤回互动#${s.id}`,
                            danger: true,
                          })
                        }
                      >
                        撤回
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          {/* Character-Dossier-style User Profile + 2-Column Model-Evaluated Tendency Bars */}
          {activeProfile && (
            <div className="grid grid-cols-1 lg:grid-cols-[1fr_270px] gap-4 items-stretch">
              <Card
                title="情绪与用户倾向参数"
                badge={<Badge tone="sky">模型评价 · 自主更新</Badge>}
                subtitle="由 Péliane 根据近期互动自主评价（无需审批），也可在右侧点编辑手动校准。"
              >
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-3.5 pt-1">
                  {[
                    { list: leftMetrics, grad: 'from-cyan-400 via-sky-500 to-fuchsia-500' },
                    { list: rightMetrics, grad: 'from-rose-500 via-pink-500 to-amber-400' },
                  ].map((col, ci) => (
                    <div key={ci} className="space-y-3">
                      {col.list.map((m) => (
                        <div key={m.key} className="space-y-1">
                          <div className="flex items-center justify-between text-xs">
                            <span className="font-medium text-zinc-700 dark:text-zinc-200 flex items-center gap-1.5">
                              <span>{m.label}</span>
                              <span className="text-[10px] font-mono text-zinc-400">{m.code}</span>
                            </span>
                            <span className="font-mono font-semibold text-zinc-900 dark:text-zinc-100">
                              {m.value}
                            </span>
                          </div>
                          {editing ? (
                            <input
                              type="range"
                              min={0}
                              max={100}
                              value={m.value}
                              onChange={(e) => {
                                const nv = Number(e.target.value);
                                setDraft((prev) => ({
                                  ...prev,
                                  metrics: prev.metrics.map((item) =>
                                    item.key === m.key ? { ...item, value: nv } : item
                                  ),
                                }));
                              }}
                              className="w-full accent-emerald-500 cursor-pointer h-2"
                            />
                          ) : (
                            <div
                              title={m.note}
                              className="h-2.5 rounded-full bg-zinc-100 dark:bg-zinc-800/90 overflow-hidden border border-zinc-200/50 dark:border-zinc-700/50"
                            >
                              <div
                                className={`h-full rounded-full bg-gradient-to-r ${col.grad} transition-all`}
                                style={{ width: `${Math.max(0, Math.min(100, Number(m.value) || 0))}%` }}
                              />
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  ))}
                </div>
              </Card>

              {/* Right-side Dossier Identity Card */}
              <Card className="flex flex-col justify-between bg-gradient-to-b from-emerald-50/60 via-white to-white dark:from-emerald-950/25 dark:via-zinc-900 dark:to-zinc-900">
                <div className="space-y-3">
                  <div className="flex items-center gap-3">
                    <div className="w-12 h-12 rounded-2xl bg-gradient-to-br from-sky-500 to-indigo-600 text-white flex items-center justify-center text-lg font-semibold shadow-sm shrink-0">
                      {(activeProfile.nickname || '本').slice(0, 1)}
                    </div>
                    <div className="min-w-0">
                      <div className="text-sm font-semibold text-zinc-900 dark:text-zinc-100 truncate">
                        {activeProfile.nickname || '本人'}
                      </div>
                      <div className="text-[11px] text-zinc-400 mt-0.5">
                        {activeProfile.updated_by === 'agent' ? 'Péliane 自主更新' : activeProfile.updated_by === 'user' ? '本人编辑' : '默认档案'}
                        {activeProfile.updated_at ? ` · ${activeProfile.updated_at}` : ''}
                      </div>
                    </div>
                  </div>
                  <p className="text-xs text-zinc-600 dark:text-zinc-300 leading-relaxed">
                    {activeProfile.tagline || '尚未写下一句话印象。'}
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {(activeProfile.interests || []).length > 0 ? (
                      activeProfile.interests.slice(0, 8).map((tag) => (
                        <Badge key={tag} tone="emerald">{tag}</Badge>
                      ))
                    ) : (
                      <span className="text-[11px] text-zinc-400">暂无兴趣标签</span>
                    )}
                  </div>
                </div>
                <div className="pt-4 mt-4 border-t border-zinc-200/70 dark:border-zinc-800 flex items-center gap-2">
                  {editing ? (
                    <>
                      <Button variant="primary" size="xs" className="flex-1" onClick={commitEdit}>
                        <Save className="w-3.5 h-3.5" /> 保存资料卡
                      </Button>
                      <Button variant="outline" size="xs" onClick={() => setEditing(false)}>
                        <X className="w-3.5 h-3.5" />
                      </Button>
                    </>
                  ) : (
                    <Button variant="outline" size="xs" className="w-full" onClick={startEdit}>
                      <Pencil className="w-3.5 h-3.5" /> 编辑用户资料卡
                    </Button>
                  )}
                </div>
              </Card>
            </div>
          )}

          {/* Structured Dossier Details / Inline Editor */}
          {activeProfile && (
            <Card
              title="用户资料卡详情"
              badge={<Badge tone="neutral"><Sparkles className="w-3 h-3" /> Agent 可自主读写 · 无需审批</Badge>}
              subtitle="支持由你在 GUI 内直接修改，也支持 Péliane 在日常互动中直接更新 user_profile.json。"
            >
              {editing && draft ? (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                  <label className="space-y-1">
                    <span className="text-zinc-500">称呼</span>
                    <input
                      value={draft.nickname || ''}
                      onChange={(e) => setDraft({ ...draft, nickname: e.target.value })}
                      className="w-full px-3 py-1.5 rounded-lg bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-700"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-zinc-500">兴趣标签（顿号或逗号分隔）</span>
                    <input
                      value={draft.interestsText || ''}
                      onChange={(e) => setDraft({ ...draft, interestsText: e.target.value })}
                      placeholder="例如：AI开发、摄影、咖啡、历史"
                      className="w-full px-3 py-1.5 rounded-lg bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-700"
                    />
                  </label>
                  <label className="space-y-1 md:col-span-2">
                    <span className="text-zinc-500">一句话印象</span>
                    <input
                      value={draft.tagline || ''}
                      onChange={(e) => setDraft({ ...draft, tagline: e.target.value })}
                      className="w-full px-3 py-1.5 rounded-lg bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-700"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-zinc-500">外貌 / 视觉特征</span>
                    <textarea
                      rows={2}
                      value={draft.appearance || ''}
                      onChange={(e) => setDraft({ ...draft, appearance: e.target.value })}
                      placeholder="例如：短头发、常穿黑衬衫…"
                      className="w-full px-3 py-1.5 rounded-lg bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-700"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-zinc-500">相处偏好与习惯</span>
                    <textarea
                      rows={2}
                      value={draft.preferences || ''}
                      onChange={(e) => setDraft({ ...draft, preferences: e.target.value })}
                      placeholder="例如：喜欢直接明了的交流，不喜欢多余 emoji…"
                      className="w-full px-3 py-1.5 rounded-lg bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-700"
                    />
                  </label>
                  <label className="space-y-1 md:col-span-2">
                    <span className="text-zinc-500">补充备注</span>
                    <textarea
                      rows={2}
                      value={draft.notes || ''}
                      onChange={(e) => setDraft({ ...draft, notes: e.target.value })}
                      className="w-full px-3 py-1.5 rounded-lg bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-700"
                    />
                  </label>
                </div>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
                  <div className="p-3 rounded-xl bg-zinc-50 dark:bg-zinc-950/40 border border-zinc-200/60 dark:border-zinc-800 space-y-1">
                    <div className="text-[11px] font-medium text-zinc-400">外貌 / 视觉特征</div>
                    <p className="text-zinc-700 dark:text-zinc-300 leading-relaxed">
                      {activeProfile.appearance || '暂未记录（发照片或对话提及后可由她自主补充）'}
                    </p>
                  </div>
                  <div className="p-3 rounded-xl bg-zinc-50 dark:bg-zinc-950/40 border border-zinc-200/60 dark:border-zinc-800 space-y-1">
                    <div className="text-[11px] font-medium text-zinc-400">相处偏好与习惯</div>
                    <p className="text-zinc-700 dark:text-zinc-300 leading-relaxed">
                      {activeProfile.preferences || '暂未记录'}
                    </p>
                  </div>
                  <div className="p-3 rounded-xl bg-zinc-50 dark:bg-zinc-950/40 border border-zinc-200/60 dark:border-zinc-800 space-y-1">
                    <div className="text-[11px] font-medium text-zinc-400">补充备注</div>
                    <p className="text-zinc-700 dark:text-zinc-300 leading-relaxed">
                      {activeProfile.notes || '暂未记录'}
                    </p>
                  </div>
                </div>
              )}
            </Card>
          )}

          {/* Legacy Domain Portrait Engine (Collapsible) */}
          {p && (
            <details className="rounded-2xl border border-zinc-200/80 dark:border-zinc-800 bg-white/95 dark:bg-zinc-900/90 p-4">
              <summary className="text-xs font-semibold text-zinc-700 dark:text-zinc-300 cursor-pointer flex items-center justify-between">
                <span>细分领域画像规则（{scope} · {p.groups?.flatMap((g) => g.items).length || 0} 项）</span>
                <span className="text-[11px] font-normal text-zinc-400">展开管理</span>
              </summary>
              <div className="mt-4 space-y-4">
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    size="xs"
                    onClick={() =>
                      onAskConfirm({
                        title: `${p.paused ? '恢复' : '暂停'}领域画像？`,
                        impact: '适用于所有范围。暂停后保留记录，停止自动提取、复核与使用。',
                        action: p.paused ? '恢复画像' : '暂停画像',
                      })
                    }
                  >
                    {p.paused ? '恢复画像' : '暂停画像'}
                  </Button>
                  <Button
                    size="xs"
                    onClick={() =>
                      onAskConfirm({
                        title: p.local ? '允许匿名复核？' : '切换为仅本地画像？',
                        impact: p.local ? '每天最多一次 Flash 请求，只发送选项编号和计数。' : '关闭画像的后台模型请求，保留本地规则。',
                        action: p.local ? '恢复画像复核' : '仅本地画像',
                      })
                    }
                  >
                    {p.local ? '允许匿名复核' : '仅本地画像'}
                  </Button>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label="领域"
                    value={currentTopic}
                    onChange={(e) => setTopic(e.target.value)}
                    className="text-xs px-2.5 py-1.5 rounded-lg bg-zinc-50 dark:bg-zinc-800 border border-zinc-200 dark:border-zinc-700"
                  >
                    {(p.topics || []).map((t) => <option key={t} value={t}>{t}</option>)}
                  </select>
                  <select
                    aria-label="维度"
                    value={currentAxis}
                    onChange={(e) => {
                      setAxis(e.target.value);
                      setVal(p.values?.[e.target.value]?.[0] || '');
                    }}
                    className="text-xs px-2.5 py-1.5 rounded-lg bg-zinc-50 dark:bg-zinc-800 border border-zinc-200 dark:border-zinc-700"
                  >
                    {axes.map((a) => <option key={a} value={a}>{a}</option>)}
                  </select>
                  <select
                    aria-label="取值"
                    value={currentVal}
                    onChange={(e) => setVal(e.target.value)}
                    className="text-xs px-2.5 py-1.5 rounded-lg bg-zinc-50 dark:bg-zinc-800 border border-zinc-200 dark:border-zinc-700"
                  >
                    {axisOptions.map((v) => <option key={v} value={v}>{v}</option>)}
                  </select>
                  <Button
                    variant="primary"
                    size="xs"
                    onClick={() =>
                      onAskConfirm({
                        title: `设置画像：${currentAxis}·${currentTopic}=${currentVal}？`,
                        impact: `范围为「${scope}」。仅替换此项的历史依据。`,
                        action: `设置画像：${currentAxis}·${currentTopic}=${currentVal}`,
                      })
                    }
                  >
                    保存为本人确认
                  </Button>
                </div>

                {(p.groups || []).map((g) => (
                  <div key={g.topic} className="space-y-2 pt-2 border-t border-zinc-100 dark:border-zinc-800">
                    <div className="text-xs font-semibold text-zinc-800 dark:text-zinc-200">{g.topic}</div>
                    {g.items.map((c) => (
                      <div key={c.id} className="p-2.5 rounded-xl border border-zinc-200/70 dark:border-zinc-800 flex items-center justify-between gap-2 text-xs">
                        <span>{c.axis} · {c.value}</span>
                        <div className="flex items-center gap-2">
                          <Badge tone={c.active ? 'emerald' : 'neutral'}>{c.status}</Badge>
                          {c.status !== '本人确认' && (
                            <Button
                              size="xs"
                              onClick={() =>
                                onAskConfirm({
                                  title: `确认画像 #${c.id}？`,
                                  impact: `确认「${g.topic} · ${c.value}」，替换此项旧依据。`,
                                  action: `确认画像#${c.id}`,
                                })
                              }
                            >
                              确认
                            </Button>
                          )}
                          <Button
                            variant="danger"
                            size="xs"
                            onClick={() =>
                              onAskConfirm({
                                title: `删除画像 #${c.id}？`,
                                impact: '删除当前维度及其所有画像依据，原聊天和独立记忆保留。',
                                action: `删除画像#${c.id}`,
                                danger: true,
                              })
                            }
                          >
                            删除
                          </Button>
                        </div>
                      </div>
                    ))}
                  </div>
                ))}
              </div>
            </details>
          )}
        </div>
      )}
    </div>
  );
}
