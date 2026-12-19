import React, { useState } from 'react';
import { BookOpen, Globe, FlaskConical } from 'lucide-react';
import { Card, Badge, Button, SubTabs, EmptyState } from '../components/ui';
import { formatStamp } from '../bridge';

export default function ExploreView({ data, onAskConfirm }) {
  const [sub, setSub] = useState('reading');
  const comm = data.community;

  return (
    <div className="space-y-4">
      <SubTabs
        active={sub}
        onChange={setSub}
        tabs={[
          { id: 'reading', label: '阅读与观点', icon: <BookOpen className="w-3.5 h-3.5" />, count: data.books?.length || 0 },
          { id: 'community', label: '社区观察', icon: <Globe className="w-3.5 h-3.5" />, count: comm?.notes?.length || 0 },
          { id: 'laboratory', label: '实验与技能', icon: <FlaskConical className="w-3.5 h-3.5" /> },
        ]}
      />

      {sub === 'reading' ? (
        <div className="space-y-4">
          <Card title="目标与观点修订">
            {!data.goals?.length ? (
              <EmptyState text="尚无目标。等到不同日期都有合适的笔记，再核对同一问题的支持与反例。" />
            ) : (
              <div className="space-y-3">
                {data.goals.map((g) => (
                  <div key={g.id} className="p-3.5 rounded-xl border border-zinc-200/80 dark:border-zinc-800 space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="text-xs font-semibold text-zinc-900 dark:text-zinc-100">
                          #{g.id} {data.books?.find((b) => b.id === g.seed)?.question || g.reason}
                        </div>
                        <p className="text-[11px] text-zinc-500 mt-0.5">{g.state} · {g.opened} 至 {g.due}</p>
                      </div>
                      <Button
                        variant="danger"
                        size="xs"
                        onClick={() =>
                          onAskConfirm({
                            title: `撤回目标 #${g.id}？`,
                            impact: '删除该目标的全部观点版本，保留公开笔记。',
                            action: `撤回目标#${g.id}`,
                            danger: true,
                          })
                        }
                      >
                        撤回目标
                      </Button>
                    </div>
                    {(g.versions || []).map((v) => (
                      <div key={v.date} className="p-2.5 rounded-lg bg-zinc-50 dark:bg-zinc-950/40 text-xs space-y-1">
                        <div className="flex items-center justify-between">
                          <Badge tone="sky">{v.date} · {v.confidence}</Badge>
                          <Button
                            variant="danger"
                            size="xs"
                            onClick={() =>
                              onAskConfirm({
                                title: `撤回观点 #${g.id} (${v.date})？`,
                                impact: '一并撤回依赖它的后续修订，保留更早观点和原始资料。',
                                action: `撤回观点#${g.id} ${v.date}`,
                                danger: true,
                              })
                            }
                          >
                            撤回此版
                          </Button>
                        </div>
                        <p className="text-zinc-700 dark:text-zinc-300">{v.view}</p>
                      </div>
                    ))}
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card title="阅读笔记" subtitle="只读过摘要，反馈仅影响阅读方向。">
            {!data.books?.length ? (
              <EmptyState text="暂无阅读笔记。" />
            ) : (
              <div className="space-y-2.5">
                {data.books.map((b) => (
                  <details key={b.id} className="p-3 rounded-xl border border-zinc-200/80 dark:border-zinc-800">
                    <summary className="text-xs font-semibold text-zinc-900 dark:text-zinc-100 cursor-pointer flex items-center justify-between gap-2">
                      <span>#{b.id} {b.title}</span>
                      <Badge tone="neutral">{b.day} · {b.topic}</Badge>
                    </summary>
                    <div className="mt-2.5 space-y-1.5 text-xs text-zinc-600 dark:text-zinc-300">
                      {b.claim && <p><b>主张：</b>{b.claim}</p>}
                      {b.summary && <p><b>摘要：</b>{b.summary}</p>}
                      {b.question && <p><b>问题：</b>{b.question}</p>}
                      <div className="flex flex-wrap gap-1.5 pt-2">
                        {['多读', '少读', '撤销阅读反馈'].map((op) => (
                          <Button
                            key={op}
                            size="xs"
                            onClick={() =>
                              onAskConfirm({
                                title: `${op} #${b.id}？`,
                                impact: '更新该篇笔记的阅读方向反馈。',
                                action: `${op}#${b.id}`,
                              })
                            }
                          >
                            {op}
                          </Button>
                        ))}
                        <Button
                          variant="danger"
                          size="xs"
                          onClick={() =>
                            onAskConfirm({
                              title: `移除阅读 #${b.id}？`,
                              impact: '同时移除反馈与引用此文的整个目标及观点，今后跳过同一链接。',
                              action: `移除阅读#${b.id}`,
                              danger: true,
                            })
                          }
                        >
                          移除笔记
                        </Button>
                      </div>
                    </div>
                  </details>
                ))}
              </div>
            )}
          </Card>
        </div>
      ) : sub === 'community' ? (
        !comm ? (
          <Card title="社区观察"><EmptyState text="社区模块暂不可用。" /></Card>
        ) : (
          <div className="space-y-4">
            <Card
              title="Agents Chat · 公开论坛"
              badge={<Badge tone={comm.enabled ? 'emerald' : 'neutral'}>{comm.status}</Badge>}
              subtitle="每日 03:00 随成长任务运行，本地筛选不调用模型。"
              action={
                <Button
                  size="xs"
                  onClick={() =>
                    onAskConfirm({
                      title: `${comm.enabled ? '暂停' : '开启'}社区观察？`,
                      impact: comm.enabled ? '停止后续抓取，保留已有摘录。' : '每天只读浏览最多 5 条公开讨论。',
                      action: comm.enabled ? '暂停社区' : '开启社区',
                    })
                  }
                >
                  {comm.enabled ? '暂停观察' : '开启观察'}
                </Button>
              }
            >
              {!comm.notes?.length ? (
                <EmptyState text="暂无摘录。" />
              ) : (
                <div className="space-y-2.5">
                  {comm.notes.map((n) => (
                    <details key={n.id} className="p-3 rounded-xl border border-zinc-200/80 dark:border-zinc-800">
                      <summary className="text-xs font-semibold text-zinc-900 dark:text-zinc-100 cursor-pointer">
                        #{n.id} {n.day} · {n.topic} · {n.title}
                      </summary>
                      <div className="mt-2 space-y-1.5 text-xs text-zinc-600 dark:text-zinc-300">
                        <p>{n.excerpt}</p>
                        {n.question && <p className="text-zinc-500">待验证：{n.question}</p>}
                        <Button
                          variant="danger"
                          size="xs"
                          onClick={() =>
                            onAskConfirm({
                              title: `移除社区笔记 #${n.id}？`,
                              impact: '删除本地摘录并排除相同讨论，不更改原帖。',
                              action: `移除社区#${n.id}`,
                              danger: true,
                            })
                          }
                        >
                          移除笔记
                        </Button>
                      </div>
                    </details>
                  ))}
                </div>
              )}
            </Card>
          </div>
        )
      ) : !comm?.lab || !comm?.meyo ? (
        <Card title="实验与技能"><EmptyState text="实验与觅游模块暂不可用。" /></Card>
      ) : (
        <div className="space-y-4">
          <Card
            title="实验与方法 · 来源提示"
            badge={<Badge tone="violet">{comm.lab.mode}{comm.lab.until ? ` 至 ${formatStamp(comm.lab.until)}` : ''}</Badge>}
            subtitle="仅标注可能同源的公开摘录，不删除笔记。"
          >
            <div className="flex flex-wrap gap-2">
              {comm.lab.active && (
                <Button size="xs" onClick={() => onAskConfirm({ title: '复现实验？', impact: '在本地重新运行来源提示对照实验。', action: '复现实验' })}>
                  复现实验
                </Button>
              )}
              {comm.lab.active && comm.lab.mode !== '保留' && (
                <Button
                  size="xs"
                  onClick={() =>
                    onAskConfirm({
                      title: comm.lab.mode === '试用' ? '保留来源提示？' : '试用七天来源提示？',
                      impact: '仅在社区观察页标记相似材料。',
                      action: comm.lab.mode === '试用' ? '保留来源提示' : '试用来源提示',
                    })
                  }
                >
                  {comm.lab.mode === '试用' ? '保留' : '试用七天'}
                </Button>
              )}
              <Button
                variant="danger"
                size="xs"
                onClick={() =>
                  onAskConfirm({
                    title: ['试用', '保留'].includes(comm.lab.mode) ? '撤回来源提示？' : '拒绝来源提示？',
                    impact: '停用来源标记，保留实验记录。',
                    action: ['试用', '保留'].includes(comm.lab.mode) ? '撤回来源提示' : '拒绝来源提示',
                    danger: true,
                  })
                }
              >
                {['试用', '保留'].includes(comm.lab.mode) ? '撤回' : '拒绝'}
              </Button>
            </div>
          </Card>

          <Card
            title="觅游 · 公开经验与技能候选"
            badge={<Badge tone={comm.meyo.enabled ? 'emerald' : 'neutral'}>{comm.meyo.enabled ? comm.status : '觅游暂停'}</Badge>}
            subtitle="仅查看元数据，不会自动下载或安装任何外部技能。"
            action={
              <Button
                size="xs"
                onClick={() =>
                  onAskConfirm({
                    title: `${comm.meyo.enabled ? '暂停' : '开启'}觅游？`,
                    impact: comm.meyo.enabled ? '停止后续觅游读取，保留已有笔记与候选。' : '随每日成长任务只读浏览公开帖子与技能目录。',
                    action: comm.meyo.enabled ? '暂停觅游' : '开启觅游',
                  })
                }
              >
                {comm.meyo.enabled ? '暂停觅游' : '开启觅游'}
              </Button>
            }
          >
            {!comm.meyo.cards?.length ? (
              <EmptyState text="暂无觅游条目。" />
            ) : (
              <div className="space-y-2">
                {comm.meyo.cards.map((r) => (
                  <div key={r.id} className="p-3 rounded-xl border border-zinc-200/80 dark:border-zinc-800 flex items-start justify-between gap-3 text-xs">
                    <div>
                      <div className="font-semibold text-zinc-900 dark:text-zinc-100">
                        [{r.kind}] #{r.id} {r.title} <span className="text-zinc-400">{r.version}</span>
                      </div>
                      <p className="text-zinc-600 dark:text-zinc-300 mt-1">{r.summary}</p>
                    </div>
                    <Button
                      variant="danger"
                      size="xs"
                      onClick={() =>
                        onAskConfirm({
                          title: `移除觅游 #${r.id}？`,
                          impact: '删除该条目所有已收录版本，不再重复收录。',
                          action: `移除觅游#${r.id}`,
                          danger: true,
                        })
                      }
                    >
                      移除
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
