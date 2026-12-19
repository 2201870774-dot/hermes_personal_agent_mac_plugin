import React, { useState } from 'react';
import { Sparkles, BookOpen, MessageSquare, CheckCircle2, FolderOpen, RefreshCw, Box, PictureInPicture2, Maximize2, Minimize2 } from 'lucide-react';
import { Badge, Button } from './ui';
import VrmStageCanvas from './VrmStageCanvas';

/**
 * AvatarStagePort (F5-5 Full-Body Live3D VRM Stage + VRMA Selector + 20%–150% Zoom + Studio Expand)
 */
export default function AvatarStagePort({
  profile,
  agentProfile,
  avatarAssets,
  vrmData,
  vrmaData,
  vrmLoading,
  stageMode,
  onChangeStageMode,
  onSelectModel,
  onSelectVrma,
  onRevealAvatarDir,
  onReloadAvatar,
  stageState,
  speaking,
  onOpenDossier,
  onOpenChatDrawer,
  onTogglePet,
  onAckSoul,
  qqStatus,
}) {
  const [expanded, setExpanded] = useState(false);
  const [zoomPct, setZoomPct] = useState(100);
  const name = agentProfile?.display_name || 'Péliane';
  const summary =
    agentProfile?.summary ||
    (profile?.status === 'verified' ? profile.summary : '本地陪伴型智能体 · Péliane');
  const thought = agentProfile?.current_thought || '';
  const soulChanged = agentProfile?.soul_status === 'changed';
  const models = avatarAssets?.models || [];
  const animations = avatarAssets?.animations || [];
  const activeModel = vrmData?.name || avatarAssets?.active || '';
  const activeAnim = vrmaData?.name || '';
  const is3D = stageMode !== 'off';

  const activityLabel = {
    idle: '在线陪伴中',
    reading: '正在阅读思考',
    thinking: '思考中',
    speaking: '交流中',
    sleeping: '夜间静默',
  }[stageState?.activity || 'idle'];

  return (
    <div
      data-port="AvatarStagePort"
      data-renderer={is3D && vrmData?.data_b64 ? 'three-vrm-f5' : 'static-companion-v2'}
      className="relative overflow-hidden rounded-2xl border border-emerald-200/70 dark:border-emerald-900/60 bg-gradient-to-br from-emerald-50/90 via-white to-teal-50/70 dark:from-emerald-950/35 dark:via-zinc-900 dark:to-teal-950/25 p-5"
    >
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="flex items-center gap-4 min-w-0 flex-1">
          {/* Full-Body Live3D VRM Stage or Static Monogram Slot */}
          {is3D && vrmData?.data_b64 ? (
            <div
              className={`relative shrink-0 rounded-2xl border border-emerald-300/50 dark:border-emerald-800/60 bg-gradient-to-b from-emerald-100/40 to-teal-100/20 dark:from-zinc-950/80 dark:to-emerald-950/40 overflow-hidden shadow-inner transition-all ${
                expanded ? 'w-72 h-[440px]' : 'w-32 h-52'
              }`}
            >
              <VrmStageCanvas
                vrmBase64={vrmData.data_b64}
                vrmaBase64={vrmaData?.data_b64 || ''}
                metrics={agentProfile?.metrics}
                fpsCap={stageMode === '60' ? 60 : 30}
                speaking={speaking}
                theme={stageState?.theme}
                zoomPct={zoomPct}
                onZoomChange={setZoomPct}
                orbitable={expanded}
              />
              <div className="absolute top-1.5 right-1.5 flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => setZoomPct(100)}
                  title="滚轮缩放 20%–150%，点此复位 100%"
                  className="px-1.5 py-0.5 rounded-md text-[9px] font-mono bg-black/55 text-emerald-200 backdrop-blur-xs cursor-pointer"
                >
                  {zoomPct}%
                </button>
                <button
                  type="button"
                  onClick={() => setExpanded((e) => !e)}
                  title={expanded ? '收起全身预览' : '展开全身舞台（支持拖拽旋转）'}
                  className="p-1 rounded-md bg-black/55 text-zinc-200 hover:text-white backdrop-blur-xs cursor-pointer"
                >
                  {expanded ? <Minimize2 className="w-3 h-3" /> : <Maximize2 className="w-3 h-3" />}
                </button>
              </div>
              <span className="absolute bottom-1.5 left-1.5 px-1.5 py-0.5 rounded-md text-[9px] font-mono bg-black/50 text-emerald-200 backdrop-blur-xs">
                全身 VRM · {stageMode}fps
              </span>
            </div>
          ) : (
            <div className="relative shrink-0">
              <div className="w-16 h-16 rounded-2xl bg-gradient-to-br from-emerald-500 to-teal-600 text-white flex items-center justify-center text-2xl font-serif font-semibold shadow-md shadow-emerald-600/20">
                {name.slice(0, 1)}
              </div>
              <span
                title={activityLabel}
                className="absolute -bottom-1 -right-1 w-4 h-4 rounded-full bg-emerald-400 ring-2 ring-white dark:ring-zinc-900 animate-pulse"
              />
            </div>
          )}

          <div className="min-w-0 flex-1 space-y-2">
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-lg font-semibold text-zinc-900 dark:text-zinc-100 tracking-tight">
                {name}
              </h2>
              <Badge tone="emerald">
                <Sparkles className="w-3 h-3" />
                {activityLabel}
              </Badge>
              <Badge tone={qqStatus === 'fresh' ? 'emerald' : 'amber'}>
                QQ · {qqStatus === 'fresh' ? '在线' : qqStatus === 'stale' ? '心跳过期' : '待核对'}
              </Badge>
              {soulChanged && (
                <button
                  type="button"
                  onClick={onAckSoul}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-amber-500/15 text-amber-700 dark:text-amber-300 border border-amber-500/30 hover:bg-amber-500/25 cursor-pointer"
                >
                  <CheckCircle2 className="w-3 h-3" />
                  内核已更新 · 点此同步
                </button>
              )}
            </div>

            <p className="text-xs text-zinc-600 dark:text-zinc-300 leading-relaxed line-clamp-2">
              {summary}
            </p>
            {thought && (
              <p className="text-[11px] text-emerald-700/90 dark:text-emerald-300/85 leading-relaxed">
                今日小记：{thought}
              </p>
            )}

            {/* Live3D Stage Controls & Model Hot-Replace Bar */}
            <div className="pt-1 flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className="inline-flex items-center rounded-lg border border-zinc-200 dark:border-zinc-700 overflow-hidden bg-white/70 dark:bg-zinc-900/70">
                {[
                  { id: 'off', label: '静默' },
                  { id: '30', label: '3D 30fps' },
                  { id: '60', label: '3D 60fps' },
                ].map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => onChangeStageMode(opt.id)}
                    className={`px-2 py-0.5 text-[10px] font-medium cursor-pointer transition-colors ${
                      stageMode === opt.id
                        ? 'bg-emerald-600 text-white'
                        : 'text-zinc-500 dark:text-zinc-400 hover:bg-zinc-100 dark:hover:bg-zinc-800'
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </span>

              {models.length > 0 ? (
                <select
                  aria-label="选择 VRM 模型"
                  value={activeModel}
                  onChange={(e) => onSelectModel(e.target.value)}
                  className="text-[11px] px-2 py-0.5 rounded-lg bg-white/80 dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-700 text-zinc-700 dark:text-zinc-200"
                >
                  {models.map((m) => (
                    <option key={m.name} value={m.name}>
                      {m.name} ({m.mb} MB)
                    </option>
                  ))}
                </select>
              ) : (
                <Badge tone="neutral">
                  <Box className="w-3 h-3" /> 暂无 .vrm 模型
                </Badge>
              )}

              {animations.length > 0 && (
                <select
                  aria-label="选择 VRMA 动作"
                  value={activeAnim}
                  onChange={(e) => onSelectVrma?.(e.target.value)}
                  className="text-[11px] px-2 py-0.5 rounded-lg bg-white/80 dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-700 text-zinc-700 dark:text-zinc-200"
                >
                  <option value="">程序化全身微动（默认）</option>
                  {animations.map((a) => (
                    <option key={a.name} value={a.name}>
                      动作：{a.name}
                    </option>
                  ))}
                </select>
              )}

              <button
                type="button"
                onClick={onRevealAvatarDir}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg border border-zinc-200 dark:border-zinc-700 bg-white/70 dark:bg-zinc-900/70 text-zinc-600 dark:text-zinc-300 hover:bg-zinc-100 dark:hover:bg-zinc-800 cursor-pointer"
                title="打开 ~/.hermes/assets/avatar/ 放入 peliane.vrm 即可热替换"
              >
                <FolderOpen className="w-3 h-3" /> 替换模型
              </button>

              {is3D && activeModel && (
                <button
                  type="button"
                  onClick={() => onReloadAvatar(activeModel)}
                  disabled={vrmLoading}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg border border-zinc-200 dark:border-zinc-700 bg-white/70 dark:bg-zinc-900/70 text-zinc-600 dark:text-zinc-300 hover:bg-zinc-100 dark:hover:bg-zinc-800 cursor-pointer disabled:opacity-50"
                >
                  <RefreshCw className={`w-3 h-3 ${vrmLoading ? 'animate-spin' : ''}`} />
                  {vrmLoading ? '加载中' : '重载'}
                </button>
              )}
            </div>
          </div>
        </div>

        <div className="flex md:flex-col items-stretch gap-2 shrink-0">
          <Button variant="outline" size="sm" onClick={onOpenDossier}>
            <BookOpen className="w-3.5 h-3.5" />
            角色资料卡
          </Button>
          <Button variant="outline" size="sm" onClick={onTogglePet}>
            <PictureInPicture2 className="w-3.5 h-3.5" />
            悬浮桌宠
          </Button>
          <Button variant="primary" size="sm" onClick={onOpenChatDrawer}>
            <MessageSquare className="w-3.5 h-3.5" />
            桌面聊天窗
          </Button>
        </div>
      </div>
    </div>
  );
}
