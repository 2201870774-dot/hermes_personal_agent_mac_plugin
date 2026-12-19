import React, { useEffect, useState } from 'react';
import { ArrowRight, Sparkles, Radio, Brain, AlertTriangle, Sliders, RotateCcw, Save, X } from 'lucide-react';
import { Card, Badge, Button } from '../components/ui';
import AvatarStagePort from '../components/AvatarStagePort';
import { CONTACT_MODES, formatStamp } from '../bridge';

export default function HomeView({
  data,
  scope,
  theme,
  vrmData,
  vrmaData,
  vrmLoading,
  stageMode,
  speaking,
  onChangeStageMode,
  onSelectModel,
  onSelectVrma,
  onRevealAvatarDir,
  onReloadAvatar,
  onNavigate,
  onOpenDossier,
  onOpenChatDrawer,
  onTogglePet,
  onSaveAgentProfile,
  onResetAgentMetrics,
  onAckSoul,
}) {
  const c = data.character;
  const ap = data.agent_profile;
  const runtime = c?.runtime || {};
  const contact = data.contact;
  const mem = data.memory;
  const candCount = mem?.candidates?.length || 0;

  const [calibrating, setCalibrating] = useState(false);
  const [draftMetrics, setDraftMetrics] = useState([]);

  useEffect(() => {
    if (ap?.metrics && !calibrating) {
      setDraftMetrics(ap.metrics.map((m) => ({ ...m })));
    }
  }, [ap, calibrating]);

  const metrics = calibrating ? draftMetrics : ap?.metrics || [];
  const posMetrics = metrics.filter((m) => m.group === 'pos');
  const negMetrics = metrics.filter((m) => m.group === 'neg');

  const readingItem = c?.highlights?.find((x) => x.kind === 'goal' || x.kind === 'book');
  const trialItem = c?.highlights?.find((x) => x.kind === 'trial');

  const warnings = [];
  if (!contact) warnings.push(runtime.contact === 'unbound' ? '主动联系未绑定' : '主动联系暂不可用');
  if (runtime.qq === 'stale') warnings.push('QQ 心跳已过期，主动联系暂停');
  if (runtime.qq === 'offline') warnings.push('QQ 通道离线，请核对 SnowLuma 登录状态');
  if (runtime.qq === 'disconnected') warnings.push('Hermes 与 QQ 桥接断开');
  if (runtime.feishu === 'unbound') warnings.push('飞书本人绑定待核对');
  for (const w of data.system?.warnings || []) warnings.push(w);

  const stageState = {
    mood: posMetrics.slice(0, 4).map((x) => x.value),
    tension: negMetrics.map((x) => x.value),
    activity: contact?.quiet ? 'sleeping' : readingItem ? 'reading' : 'idle',
    theme,
    speakingLevel: 0,
  };

  const commitCalibration = () => {
    if (onSaveAgentProfile) {
      onSaveAgentProfile({ metrics: draftMetrics });
    }
    setCalibrating(false);
  };

  return (
    <div className="space-y-4">
      <AvatarStagePort
        profile={c?.identity}
        agentProfile={ap}
        avatarAssets={data.avatar_assets}
        vrmData={vrmData}
        vrmaData={vrmaData}
        vrmLoading={vrmLoading}
        stageMode={stageMode}
        onChangeStageMode={onChangeStageMode}
        onSelectModel={onSelectModel}
        onSelectVrma={onSelectVrma}
        onRevealAvatarDir={onRevealAvatarDir}
        onReloadAvatar={onReloadAvatar}
        stageState={stageState}
        speaking={speaking}
        qqStatus={runtime.qq}
        onOpenDossier={onOpenDossier}
        onOpenChatDrawer={onOpenChatDrawer}
        onTogglePet={onTogglePet}
        onAckSoul={onAckSoul}
      />

      {candCount > 0 && (
        <div className="rounded-2xl border border-amber-200 dark:border-amber-800/60 bg-amber-50/80 dark:bg-amber-950/30 px-4 py-3 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 text-xs text-amber-900 dark:text-amber-200">
            <Brain className="w-4 h-4 shrink-0 text-amber-600 dark:text-amber-400" />
            <span>
              夜间巩固产生了 <b>{candCount}</b> 条待确认候选记忆，等待你审阅。
            </span>
          </div>
          <Button variant="primary" size="xs" onClick={() => onNavigate('memory')}>
            前往审阅 <ArrowRight className="w-3 h-3" />
          </Button>
        </div>
      )}

      {warnings.length > 0 && (
        <div className="rounded-2xl border border-rose-200 dark:border-rose-900/60 bg-rose-50/70 dark:bg-rose-950/30 px-4 py-3 flex items-start gap-2.5 text-xs text-rose-800 dark:text-rose-200">
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-rose-600 dark:text-rose-400" />
          <span>{warnings.join('；')}。</span>
        </div>
      )}

      {/* 12-Dimension Symmetric Round-Character Expression State (6 Positive / 6 Tension) */}
      <Card
        title="表达状态 · 圆形人物 12 维"
        badge={<Badge tone="neutral">左 6 正向（4 基准） / 右 6 张力</Badge>}
        subtitle="负面张力遵循低基线、4 小时快速回落与工作排障自动退让护栏；Agent 可自主更新，也可手动校准。"
        action={
          <div className="flex items-center gap-1.5">
            {calibrating ? (
              <>
                <Button variant="primary" size="xs" onClick={commitCalibration}>
                  <Save className="w-3 h-3" /> 保存
                </Button>
                <Button variant="outline" size="xs" onClick={() => setCalibrating(false)}>
                  <X className="w-3 h-3" />
                </Button>
              </>
            ) : (
              <>
                <Button
                  variant="outline"
                  size="xs"
                  onClick={() => {
                    setDraftMetrics((ap?.metrics || []).map((m) => ({ ...m })));
                    setCalibrating(true);
                  }}
                >
                  <Sliders className="w-3 h-3" /> 校准
                </Button>
                <Button variant="ghost" size="xs" onClick={onResetAgentMetrics} title="复位全部 12 维至默认基线">
                  <RotateCcw className="w-3 h-3" /> 复位
                </Button>
                <Button variant="ghost" size="xs" onClick={() => onNavigate('interactions')}>
                  趋势 <ArrowRight className="w-3 h-3" />
                </Button>
              </>
            )}
          </div>
        }
      >
        <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
          {/* Left 6: Positive */}
          <div className="space-y-2.5">
            <div className="text-[11px] font-semibold text-emerald-700 dark:text-emerald-400 pb-1 border-b border-zinc-100 dark:border-zinc-800 flex items-center justify-between">
              <span>正向表达与动力（前 4 项为核心基准）</span>
              <span className="font-normal text-zinc-400">0–100</span>
            </div>
            {posMetrics.map((m) => (
              <div key={m.key} className="space-y-1">
                <div className="flex items-center justify-between text-xs">
                  <span className="text-zinc-700 dark:text-zinc-200 font-medium flex items-center gap-1.5">
                    <span>{m.label}</span>
                    <span className="text-[10px] font-mono text-zinc-400">{m.code}</span>
                    {m.core && <span className="text-[9px] px-1 rounded bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">基准</span>}
                  </span>
                  <span className="font-mono font-semibold text-zinc-900 dark:text-zinc-100">{m.value}</span>
                </div>
                {calibrating ? (
                  <input
                    type="range"
                    min={m.limits?.[0] ?? 0}
                    max={m.limits?.[1] ?? 100}
                    value={m.value}
                    onChange={(e) => {
                      const nv = Number(e.target.value);
                      setDraftMetrics((prev) => prev.map((it) => (it.key === m.key ? { ...it, value: nv } : it)));
                    }}
                    className="w-full accent-emerald-500 cursor-pointer h-2"
                  />
                ) : (
                  <div
                    title={`${m.note}（基线 ${m.base}）`}
                    className="relative h-2 rounded-full bg-zinc-100 dark:bg-zinc-800/90 overflow-hidden"
                  >
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-cyan-400 via-emerald-500 to-teal-400 transition-all"
                      style={{ width: `${Math.max(0, Math.min(100, Number(m.value) || 0))}%` }}
                    />
                    <div
                      className="absolute top-0 bottom-0 w-0.5 bg-zinc-400/75 dark:bg-zinc-300/60"
                      style={{ left: `${m.base}%` }}
                    />
                  </div>
                )}
              </div>
            ))}
          </div>

          {/* Right 6: Round-Character Tension / Negative */}
          <div className="space-y-2.5">
            <div className="text-[11px] font-semibold text-rose-700 dark:text-rose-400 pb-1 border-b border-zinc-100 dark:border-zinc-800 flex items-center justify-between">
              <span>张力与生活感维度（任务态自动退让）</span>
              <span className="font-normal text-zinc-400">4h 半衰期</span>
            </div>
            {negMetrics.map((m) => (
              <div key={m.key} className="space-y-1">
                <div className="flex items-center justify-between text-xs">
                  <span className="text-zinc-700 dark:text-zinc-200 font-medium flex items-center gap-1.5">
                    <span>{m.label}</span>
                    <span className="text-[10px] font-mono text-zinc-400">{m.code}</span>
                  </span>
                  <span className="font-mono font-semibold text-zinc-900 dark:text-zinc-100">{m.value}</span>
                </div>
                {calibrating ? (
                  <input
                    type="range"
                    min={m.limits?.[0] ?? 0}
                    max={m.limits?.[1] ?? 100}
                    value={m.value}
                    onChange={(e) => {
                      const nv = Number(e.target.value);
                      setDraftMetrics((prev) => prev.map((it) => (it.key === m.key ? { ...it, value: nv } : it)));
                    }}
                    className="w-full accent-rose-500 cursor-pointer h-2"
                  />
                ) : (
                  <div
                    title={`${m.note}（默认基线 ${m.base}）`}
                    className="relative h-2 rounded-full bg-zinc-100 dark:bg-zinc-800/90 overflow-hidden"
                  >
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-rose-500 via-pink-500 to-amber-400 transition-all"
                      style={{ width: `${Math.max(0, Math.min(100, Number(m.value) || 0))}%` }}
                    />
                    <div
                      className="absolute top-0 bottom-0 w-0.5 bg-zinc-400/75 dark:bg-zinc-300/60"
                      style={{ left: `${m.base}%` }}
                    />
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      </Card>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card
          title={readingItem?.kind === 'goal' ? '正在追问' : '最近读过'}
          badge={<Badge tone="sky">全局</Badge>}
          action={
            <Button variant="ghost" size="xs" onClick={() => onNavigate('explore')}>
              阅读轨迹 <ArrowRight className="w-3 h-3" />
            </Button>
          }
        >
          {readingItem ? (
            <div>
              <h3 className="text-sm font-medium text-zinc-900 dark:text-zinc-100">{readingItem.title}</h3>
              <p className="text-xs text-zinc-500 dark:text-zinc-400 mt-1">
                {[readingItem.date, readingItem.detail].filter(Boolean).join(' · ')}
              </p>
            </div>
          ) : (
            <p className="text-xs text-zinc-500 dark:text-zinc-400">
              {c?.availability?.reading === 'paused' ? '自主阅读已暂停。' : '还没有公开阅读笔记。'}
            </p>
          )}
        </Card>

        <Card
          title="相处中的变化"
          badge={<Badge tone="violet">{c?.scope || scope}</Badge>}
          action={
            <Button variant="ghost" size="xs" onClick={() => onNavigate('interactions')}>
              互动与试调 <ArrowRight className="w-3 h-3" />
            </Button>
          }
        >
          {trialItem ? (
            <div>
              <p className="text-xs text-zinc-800 dark:text-zinc-200">
                {trialItem.title} · {trialItem.detail}
              </p>
              <p className="text-[11px] text-zinc-400 mt-1">
                {c?.availability?.trial === 'paused' ? '已暂停 · ' : ''}至 {formatStamp(trialItem.until)}
              </p>
            </div>
          ) : (
            <p className="text-xs text-zinc-500 dark:text-zinc-400">
              {c?.availability?.trial === 'paused' ? '反思试调已暂停。' : '当前范围没有进行中的反思试调。'}
            </p>
          )}
        </Card>
      </div>

      {contact?.sharing && (
        <Card
          title="想分享的内容"
          badge={<Badge tone="amber">{contact.sharing.kind} · 候选</Badge>}
          action={
            <Button variant="outline" size="xs" onClick={() => onNavigate('channels')}>
              查看候选 <ArrowRight className="w-3 h-3" />
            </Button>
          }
        >
          <p className="text-xs text-zinc-700 dark:text-zinc-300 leading-relaxed">
            {contact.sharing.kind === '回顾' && !c?.personal
              ? '切换至个人范围查看共同经历回顾。'
              : contact.sharing.body}
          </p>
          <p className="text-[11px] text-zinc-400 mt-1.5">尚未发送 · 仍需检查时机、静默与频率。</p>
        </Card>
      )}

      <Card
        title="通道与系统速览"
        action={
          <div className="flex gap-1.5">
            <Button variant="ghost" size="xs" onClick={() => onNavigate('channels')}>
              <Radio className="w-3 h-3" /> 消息与通道
            </Button>
            <Button variant="ghost" size="xs" onClick={() => onNavigate('system')}>
              <Sparkles className="w-3 h-3" /> 系统与存储
            </Button>
          </div>
        }
      >
        <div className="flex flex-wrap gap-2">
          <Badge tone={runtime.qq === 'fresh' ? 'emerald' : 'amber'}>
            SnowLuma QQ · {{ fresh: '心跳正常', stale: '心跳过期', offline: '离线', disconnected: '桥接断开' }[runtime.qq] || '未知'}
          </Badge>
          <Badge tone={runtime.feishu === 'configured' ? 'emerald' : 'neutral'}>
            飞书 · {{ configured: '已配置', disabled: '未启用', unbound: '待核对' }[runtime.feishu] || '未知'}
          </Badge>
          <Badge tone={data.system?.calendar_helper === 'helpers' ? 'emerald' : 'neutral'}>
            Apple 日历 · {data.system?.calendar_helper === 'helpers' ? 'Helper 就绪' : data.system?.calendar_helper || '就绪'}
          </Badge>
          <Badge tone={mem?.vec ? 'emerald' : 'neutral'}>
            Memory 2.0 · {mem?.vec ? 'ONNX 语义检索就绪' : 'FTS5 文本模式'}
          </Badge>
          {contact && (
            <Badge tone="sky">
              主动联系 · {CONTACT_MODES[contact.mode] || contact.mode}
              {contact.muted ? ' · 已静默' : contact.quiet ? ' · 夜间静默' : ''}
            </Badge>
          )}
        </div>
      </Card>
    </div>
  );
}
