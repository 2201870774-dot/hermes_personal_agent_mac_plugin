import React from 'react';
import { HardDrive, ShieldCheck, Cpu } from 'lucide-react';
import { Card, Badge, Button } from '../components/ui';

export default function SystemView({ data, onAskConfirm }) {
  const sys = data.system || {};
  const usageItems = data.usage?.items || [];

  return (
    <div className="space-y-4">
      {/* Storage & Watermark Health Card */}
      <Card
        title="本地存储与健康水位"
        badge={<Badge tone={sys.warnings?.length ? 'amber' : 'emerald'}>{sys.warnings?.length ? '有水位提醒' : '全部健康'}</Badge>}
        subtitle="每日 03:00 自动执行插件库 WAL 截断、条件 VACUUM、qq-days 季度归档与 SnowLuma 白名单缓存清理。"
      >
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 mb-3">
          <div className="p-3 rounded-xl bg-zinc-50 dark:bg-zinc-950/40 border border-zinc-200/70 dark:border-zinc-800">
            <div className="text-[11px] text-zinc-500 flex items-center gap-1.5">
              <HardDrive className="w-3.5 h-3.5 text-emerald-600" /> 插件数据库总计
            </div>
            <div className="text-lg font-semibold text-zinc-900 dark:text-zinc-100 mt-0.5">
              {sys.plugin_db_kb ?? '—'} <span className="text-xs font-normal text-zinc-400">KiB ({sys.plugin_db_count ?? 0} 个库)</span>
            </div>
          </div>
          <div className="p-3 rounded-xl bg-zinc-50 dark:bg-zinc-950/40 border border-zinc-200/70 dark:border-zinc-800">
            <div className="text-[11px] text-zinc-500 flex items-center gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-sky-600" /> 通信安全边界
            </div>
            <div className="text-sm font-semibold text-zinc-900 dark:text-zinc-100 mt-1">
              常驻 NDJSON-stdio · 0 开放端口
            </div>
          </div>
          <div className="p-3 rounded-xl bg-zinc-50 dark:bg-zinc-950/40 border border-zinc-200/70 dark:border-zinc-800">
            <div className="text-[11px] text-zinc-500 flex items-center gap-1.5">
              <Cpu className="w-3.5 h-3.5 text-violet-600" /> 日历 Helper 位置
            </div>
            <div className="text-sm font-semibold text-zinc-900 dark:text-zinc-100 mt-1">
              {sys.calendar_helper === 'helpers' ? '~/.hermes/helpers (已隐藏)' : sys.calendar_helper || '就绪'}
            </div>
          </div>
        </div>
        {(sys.db_items || []).length > 0 && (
          <div className="flex flex-wrap gap-2">
            {sys.db_items.map((item) => (
              <Badge key={item.name} tone="neutral">
                {item.name} · {item.kb} KiB
              </Badge>
            ))}
          </div>
        )}
      </Card>

      {/* Usage Table */}
      <Card
        title="成长用量 · 近 7 天"
        badge={<Badge tone="sky">Flash 估算 {data.usage?.cost || '¥0'}</Badge>}
        subtitle="仅统计后台成长任务用量，日常聊天不计入。"
      >
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left border-collapse">
            <thead>
              <tr className="border-b border-zinc-200 dark:border-zinc-800 text-zinc-500">
                <th className="py-2 pr-3 font-medium">用途</th>
                <th className="py-2 pr-3 font-medium">模型</th>
                <th className="py-2 pr-3 font-medium">完成 / 申请</th>
                <th className="py-2 pr-3 font-medium">输入 tokens</th>
                <th className="py-2 font-medium">输出 tokens</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800/80">
              {usageItems.map((v, i) => (
                <tr key={i} className="text-zinc-700 dark:text-zinc-300">
                  <td className="py-2 pr-3 font-medium">{v.name}</td>
                  <td className="py-2 pr-3 text-zinc-500">{v.model}</td>
                  <td className="py-2 pr-3">{v.ok} / {v.count}</td>
                  <td className="py-2 pr-3 font-mono">{v.inputs}</td>
                  <td className="py-2 font-mono">{v.outputs}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Growth Switches & Model Permissions */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card
          title="成长控制 · 所有范围"
          action={
            <div className="flex gap-1.5">
              <Button
                variant="primary"
                size="xs"
                onClick={() =>
                  onAskConfirm({
                    title: `${data.paused ? '恢复' : '暂停'}成长？`,
                    impact: '保留单项开关与已有记录，不改变 QQ 推送。',
                    action: data.paused ? '恢复成长' : '暂停成长',
                  })
                }
              >
                {data.paused ? '恢复成长' : '暂停成长'}
              </Button>
              <Button
                size="xs"
                onClick={() =>
                  onAskConfirm({
                    title: '切换为仅本地成长？',
                    impact: '关闭成长的模型调用，公开 RSS 仍会联网获取。',
                    action: '仅本地成长',
                  })
                }
              >
                仅本地成长
              </Button>
            </div>
          }
        >
          <div className="divide-y divide-zinc-100 dark:divide-zinc-800">
            {Object.entries(data.modules || {}).map(([name, on]) => (
              <div key={name} className="py-2.5 flex items-center justify-between gap-2 text-xs">
                <span className="text-zinc-700 dark:text-zinc-300">{name}</span>
                <div className="flex items-center gap-2">
                  <Badge tone={on ? 'emerald' : 'neutral'}>{on ? '已开启' : '已暂停'}</Badge>
                  <Button
                    size="xs"
                    onClick={() =>
                      onAskConfirm({
                        title: `${on ? '暂停' : '恢复'}${name}？`,
                        impact: `${on ? '暂停' : '恢复'}${name}，其他开关保持原设置。`,
                        action: `${on ? '暂停' : '恢复'}${name}`,
                      })
                    }
                  >
                    {on ? '暂停' : '恢复'}
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card title="成长模型权限">
          <div className="divide-y divide-zinc-100 dark:divide-zinc-800">
            {[
              ['阅读与观点', data.readLocal, '仅本地阅读', '恢复深度阅读'],
              ['反思与校准', data.reflectLocal, '仅本地反思', '恢复深度反思'],
            ].map(([title, local, disable, enable]) => (
              <div key={title} className="py-3 flex items-center justify-between gap-2 text-xs">
                <span className="text-zinc-700 dark:text-zinc-300">{title}</span>
                <div className="flex items-center gap-2">
                  <Badge tone={local ? 'neutral' : 'sky'}>{local ? '仅本地' : '允许模型'}</Badge>
                  <Button
                    size="xs"
                    onClick={() =>
                      onAskConfirm({
                        title: `${local ? enable : disable}？`,
                        impact: local ? '后续满足条件时会调用模型，可能产生费用。' : '关闭这一组的模型调用。',
                        action: local ? enable : disable,
                      })
                    }
                  >
                    {local ? enable : disable}
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}
