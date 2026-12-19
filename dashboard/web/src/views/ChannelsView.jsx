import React, { useState } from 'react';
import { Radio, Calendar, Bell, History, MessageSquare } from 'lucide-react';
import { Card, Badge, Button, SubTabs, EmptyState } from '../components/ui';
import { CONTACT_MODES } from '../bridge';

const RECORD_LABELS = {
  preview: '本机预演',
  sent: '接口成功',
  denied: '平台拒绝',
  unknown: '结果未知',
  auth: '鉴权失败',
  sending: '提交中',
  cancelled: '已取消',
  limited: '超出额度',
  merged: '已合并',
  unavailable: '不可用',
};

const PROFILE_DESC = [
  '优先处理邮件与事务，早晚窗口考虑问候，到期关注另行评估。',
  '只保留邮件与事务，暂停所有社交联系。',
  '增加 15:00 至 15:10 的问候窗口，仍共享原社交上限。',
  '暂停自主投递及预演候选。保留巡检和明确委托。',
];

export default function ChannelsView({ data, onAskConfirm, onOpenChatDrawer }) {
  const [sub, setSub] = useState('overview');
  const runtime = data.character?.runtime || {};
  const x = data.contact;

  const contactAsk = (title, q, impact, danger = false) =>
    onAskConfirm({
      title,
      action: `联系·${q}`,
      impact: impact || '修改所有范围的主动联系设置。不会开启正式投递，也不会变更原生提醒。',
      danger,
    });

  return (
    <div className="space-y-4">
      {/* AstrBot-style 4 Equal Parallel Channels Wall */}
      <Card
        title="平行消息通道状态墙"
        subtitle="桌面聊天窗 / SnowLuma QQ / Hermes / 飞书四渠道地位平等，共享同一人格与记忆，仅规则存在差异。"
      >
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <div className="p-3.5 rounded-xl border border-zinc-200/80 dark:border-zinc-800 bg-zinc-50/50 dark:bg-zinc-950/30 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-zinc-900 dark:text-zinc-100">SnowLuma QQ</span>
              <Badge tone={runtime.qq === 'fresh' ? 'emerald' : 'amber'}>
                {{ fresh: '在线', stale: '过期', offline: '离线', disconnected: '断开' }[runtime.qq] || '未知'}
              </Badge>
            </div>
            <p className="text-[11px] text-zinc-500">03:00 日切 · 分泡 · 仅本人私聊</p>
          </div>

          <div className="p-3.5 rounded-xl border border-zinc-200/80 dark:border-zinc-800 bg-zinc-50/50 dark:bg-zinc-950/30 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-zinc-900 dark:text-zinc-100">Hermes App / CLI</span>
              <Badge tone="emerald">本机常驻</Badge>
            </div>
            <p className="text-[11px] text-zinc-500">本机直接会话 · 支持 cwd 隔离</p>
          </div>

          <div className="p-3.5 rounded-xl border border-zinc-200/80 dark:border-zinc-800 bg-zinc-50/50 dark:bg-zinc-950/30 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-zinc-900 dark:text-zinc-100">飞书通道</span>
              <Badge tone={runtime.feishu === 'configured' ? 'emerald' : 'neutral'}>
                {{ configured: '已配置', disabled: '未启用', unbound: '待核对' }[runtime.feishu] || '未知'}
              </Badge>
            </div>
            <p className="text-[11px] text-zinc-500">owner_hash 绑定 · 独立平台会话</p>
          </div>

          <div className="p-3.5 rounded-xl border border-emerald-200/80 dark:border-emerald-900/50 bg-emerald-50/40 dark:bg-emerald-950/20 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-zinc-900 dark:text-zinc-100">桌面聊天窗</span>
              <Badge tone="emerald">已接入</Badge>
            </div>
            <div className="flex items-center justify-between gap-2">
              <p className="text-[11px] text-zinc-500">克隆 QQ 规则 · 03:00 日切 · 分泡</p>
              <button
                type="button"
                onClick={onOpenChatDrawer}
                className="text-[11px] text-emerald-600 dark:text-emerald-400 hover:underline cursor-pointer"
              >
                定位聊天窗
              </button>
            </div>
          </div>
        </div>

        <div className="mt-3 pt-3 border-t border-zinc-200/70 dark:border-zinc-800 flex flex-wrap items-center gap-2 text-xs">
          <Calendar className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
          <span className="text-zinc-600 dark:text-zinc-300">日历只读源：</span>
          <Badge tone={data.system?.calendar_helper === 'helpers' ? 'emerald' : 'amber'}>
            Apple 日历 Helper · {data.system?.calendar_helper === 'helpers' ? '~/.hermes/helpers (隐藏就绪)' : data.system?.calendar_helper || '就绪'}
          </Badge>
        </div>
      </Card>

      <SubTabs
        active={sub}
        onChange={setSub}
        tabs={[
          { id: 'overview', label: '主动联系', icon: <Radio className="w-3.5 h-3.5" /> },
          { id: 'preferences', label: '打扰偏好', icon: <Bell className="w-3.5 h-3.5" /> },
          { id: 'records', label: '联系记录', icon: <History className="w-3.5 h-3.5" />, count: x?.history?.length || 0 },
        ]}
      />

      {!x ? (
        <Card title="主动联系暂不可用">
          <EmptyState text="请检查本人授权与 peliane-contact 插件状态，其他成长功能不受影响。" />
        </Card>
      ) : sub === 'overview' ? (
        <div className="space-y-4">
          <Card
            title={CONTACT_MODES[x.mode] || x.mode}
            badge={<Badge tone="emerald">QQ · OneBot 私聊</Badge>}
            subtitle={x.summary}
            action={
              x.mode === 'preview' || x.mode === 'live' ? (
                <Button
                  variant="danger"
                  size="xs"
                  onClick={() =>
                    contactAsk('停止主动联系？', '暂停主动联系', '停止巡检，清空待发项和关注清单，保留原生提醒。', true)
                  }
                >
                  停止主动联系
                </Button>
              ) : (
                <Button
                  variant="primary"
                  size="xs"
                  onClick={() =>
                    contactAsk('恢复 72 小时预演？', '恢复主动预演', '从现在重新筛选，清空待发项和关注清单，不发送。')
                  }
                >
                  恢复 72 小时预演
                </Button>
              )
            }
          >
            <div className="grid grid-cols-3 gap-3 mt-1">
              <div className="p-3 rounded-xl bg-zinc-50 dark:bg-zinc-950/40 border border-zinc-200/60 dark:border-zinc-800">
                <div className="text-[11px] text-zinc-500">今日邮件与事务</div>
                <div className="text-lg font-semibold text-zinc-900 dark:text-zinc-100 mt-0.5">
                  {x.counts[0]} <span className="text-xs font-normal text-zinc-400">/ 3 条</span>
                </div>
              </div>
              <div className="p-3 rounded-xl bg-zinc-50 dark:bg-zinc-950/40 border border-zinc-200/60 dark:border-zinc-800">
                <div className="text-[11px] text-zinc-500">近 7 天社交</div>
                <div className="text-lg font-semibold text-zinc-900 dark:text-zinc-100 mt-0.5">
                  {x.counts[1]}{' '}
                  <span className="text-xs font-normal text-zinc-400">
                    {x.regular && !x.preferences?.low ? '/ 2 条' : '/ 1 条'}
                  </span>
                </div>
              </div>
              <div className="p-3 rounded-xl bg-zinc-50 dark:bg-zinc-950/40 border border-zinc-200/60 dark:border-zinc-800">
                <div className="text-[11px] text-zinc-500">原生 QQ 提醒</div>
                <div className="text-lg font-semibold text-zinc-900 dark:text-zinc-100 mt-0.5">
                  {x.jobs?.length ?? '—'} <span className="text-xs font-normal text-zinc-400">项</span>
                </div>
              </div>
            </div>
          </Card>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <Card title="来源与事务开关" subtitle={x.radar}>
              <div className="divide-y divide-zinc-100 dark:divide-zinc-800">
                {[...x.switches.slice(0, 4), { label: '只看截止邮件', on: x.deadline, yes: '只看截止邮件', no: '恢复重点邮件' }].map((s) => (
                  <div key={s.label} className="py-2.5 flex items-center justify-between gap-2 text-xs">
                    <span className="text-zinc-700 dark:text-zinc-300">{s.label}</span>
                    <div className="flex items-center gap-2">
                      <Badge tone={s.on ? 'emerald' : 'neutral'}>{s.on ? '已开启' : '已关闭'}</Badge>
                      <Button
                        size="xs"
                        onClick={() => contactAsk(`${s.on ? '关闭' : '开启'}${s.label}？`, s.on ? s.no : s.yes)}
                      >
                        {s.on ? '关闭' : '开启'}
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            </Card>

            <Card title="分享、社交与关注">
              <div className="divide-y divide-zinc-100 dark:divide-zinc-800">
                {[...x.extras, ...x.switches.slice(4, -1)].map((s) => (
                  <div key={s.label} className="py-2.5 flex items-center justify-between gap-2 text-xs">
                    <span className="text-zinc-700 dark:text-zinc-300">{s.label}</span>
                    <div className="flex items-center gap-2">
                      <Badge tone={s.on ? 'emerald' : 'neutral'}>{s.on ? '已开启' : '已关闭'}</Badge>
                      <Button
                        size="xs"
                        onClick={() => contactAsk(`${s.on ? '关闭' : '开启'}${s.label}？`, s.on ? s.no : s.yes)}
                      >
                        {s.on ? '关闭' : '开启'}
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
              <div className="mt-3 pt-3 border-t border-zinc-100 dark:border-zinc-800">
                <div className="text-[11px] text-zinc-500 mb-2">闲聊话题</div>
                <div className="flex flex-wrap gap-1.5">
                  {Object.entries(x.topics || {}).map(([k, v]) => (
                    <Button
                      key={k}
                      size="xs"
                      variant={v ? 'primary' : 'outline'}
                      onClick={() =>
                        contactAsk(
                          `${v ? '不再聊' : '允许聊'}「${k}」？`,
                          `${v ? '不再聊' : '可以聊'}${k}`,
                          v ? '撤销该兴趣及相关关注。' : '允许在合适的时间聊这个话题。'
                        )
                      }
                    >
                      {v ? `✓ ${k}` : `＋ ${k}`}
                    </Button>
                  ))}
                </div>
              </div>
            </Card>
          </div>
        </div>
      ) : sub === 'preferences' ? (
        <div className="space-y-4">
          <Card title={`打扰偏好 · ${x.profile}`} subtitle="模式在单项开关上进一步限制联系，切换模式不会重置订阅与预算。">
            <div className="divide-y divide-zinc-100 dark:divide-zinc-800">
              {x.profiles.map((k, i) => (
                <div key={k} className="py-3 flex items-center justify-between gap-3">
                  <div>
                    <div className="text-xs font-semibold text-zinc-900 dark:text-zinc-100">{k}</div>
                    <p className="text-[11px] text-zinc-500 mt-0.5">{PROFILE_DESC[i]}</p>
                  </div>
                  {k === x.profile ? (
                    <Badge tone="emerald">使用中</Badge>
                  ) : (
                    <Button size="xs" onClick={() => contactAsk(`切换至「${k}」？`, `联系模式${k}`, PROFILE_DESC[i])}>
                      切换
                    </Button>
                  )}
                </div>
              ))}
            </div>
          </Card>

          <Card title="静默与频率">
            <div className="flex items-center justify-between gap-3 text-xs py-2">
              <span className="text-zinc-700 dark:text-zinc-300">每日 22:30 至次日 08:30 · 北京时间</span>
              <div className="flex items-center gap-2">
                <Badge tone={x.muted || x.quiet ? 'amber' : 'emerald'}>
                  {x.muted ? '手动静默中' : x.quiet ? '夜间静默中' : '非静默时段'}
                </Badge>
                <Button
                  size="xs"
                  onClick={() =>
                    contactAsk(
                      x.muted ? '解除今日静默？' : '开启今日静默？',
                      x.muted ? '解除今日静默' : '今天别打扰我',
                      x.muted ? '恢复原有规则，仍遵守夜间静默。' : '静默至明早 08:30，原生提醒除外。'
                    )
                  }
                >
                  {x.muted ? '解除今日静默' : '今天别打扰我'}
                </Button>
              </div>
            </div>
          </Card>
        </div>
      ) : (
        <div className="space-y-4">
          <Card title="联系记录 · 最近 30 天" subtitle="预演仅保存在本机，接口回执不代表已读；不保存原始聊天副本。">
            {!x.history.length ? (
              <EmptyState text="暂无联系记录。" />
            ) : (
              <div className="space-y-2.5">
                {x.history.map((v, idx) => (
                  <div
                    key={v.id || idx}
                    className="p-3 rounded-xl border border-zinc-200/70 dark:border-zinc-800 bg-zinc-50/40 dark:bg-zinc-950/30 space-y-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-zinc-800 dark:text-zinc-200">
                        {v.kind} · {v.time}
                      </span>
                      <Badge tone={v.status === 'sent' ? 'emerald' : 'neutral'}>
                        {RECORD_LABELS[v.status] || '待核对'}
                      </Badge>
                    </div>
                    {v.body && <p className="text-xs text-zinc-600 dark:text-zinc-300">{v.body}</p>}
                    {v.id && ['sent', 'preview'].includes(v.status) && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-1">
                        <Badge tone="neutral">#{v.id} · {v.vote || '未反馈'}</Badge>
                        {['喜欢这类', '少发这类', '换个时段', ...(v.vote ? ['撤销联系反馈'] : [])].map((op) => (
                          <Button
                            key={op}
                            size="xs"
                            variant="ghost"
                            onClick={() =>
                              contactAsk(
                                `${op} #${v.id}？`,
                                `${op}#${v.id}`,
                                '每条记录保留一次选择，可随时撤销。'
                              )
                            }
                          >
                            {op}
                          </Button>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card title="最近巡检">
            {!x.checks.length ? (
              <EmptyState text="暂无巡检记录。" />
            ) : (
              <div className="divide-y divide-zinc-100 dark:divide-zinc-800 text-xs">
                {x.checks.map((t, i) => (
                  <div key={i} className="py-2 flex items-center justify-between gap-3">
                    <span className="font-mono text-[11px] text-zinc-400">{t.time}</span>
                    <span className="text-zinc-700 dark:text-zinc-300">{t.reason}</span>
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
