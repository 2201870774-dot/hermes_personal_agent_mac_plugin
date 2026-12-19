import React, { useMemo, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Calendar as CalendarIcon,
  List,
  Columns3,
  Clock,
  CheckSquare,
  Sparkles,
  Bell,
} from 'lucide-react';
import { Card, Badge, Button, SubTabs, EmptyState } from '../components/ui';

const WEEKDAYS = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'];

const KIND_META = {
  event: {
    label: '当日活动',
    tone: 'sky',
    dot: 'bg-sky-500',
    chip: 'bg-sky-500/15 text-sky-700 dark:text-sky-300 border-sky-500/30',
    icon: Clock,
  },
  todo: {
    label: '待办事项',
    tone: 'emerald',
    dot: 'bg-emerald-500',
    chip: 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30',
    icon: CheckSquare,
  },
  interaction: {
    label: '值得记录的互动',
    tone: 'violet',
    dot: 'bg-violet-500',
    chip: 'bg-violet-500/15 text-violet-700 dark:text-violet-300 border-violet-500/30',
    icon: Sparkles,
  },
  reminder: {
    label: '提醒与关注',
    tone: 'amber',
    dot: 'bg-amber-500',
    chip: 'bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30',
    icon: Bell,
  },
};

function parseIsoDay(iso) {
  const [y, m, d] = (iso || '2026-12-18').split('-').map(Number);
  return new Date(y, (m || 1) - 1, d || 1);
}

function toIsoDay(dt) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}`;
}

function buildMonthCells(year, monthIdx) {
  const first = new Date(year, monthIdx, 1);
  const mondayOffset = (first.getDay() + 6) % 7;
  const start = new Date(year, monthIdx, 1 - mondayOffset);
  const cells = [];
  for (let i = 0; i < 42; i++) {
    const dt = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i);
    cells.push({
      iso: toIsoDay(dt),
      date: dt,
      inMonth: dt.getMonth() === monthIdx,
    });
  }
  return cells;
}

function buildWeekCells(anchorIso) {
  const dt = parseIsoDay(anchorIso);
  const mondayOffset = (dt.getDay() + 6) % 7;
  const monday = new Date(dt.getFullYear(), dt.getMonth(), dt.getDate() - mondayOffset);
  return Array.from({ length: 7 }, (_, i) => {
    const d = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + i);
    return { iso: toIsoDay(d), date: d, inMonth: true };
  });
}

export default function CalendarView({ data }) {
  const cal = data.calendar || { today: toIsoDay(new Date()), apple_status: 'unknown', entries: [] };
  const todayIso = cal.today || toIsoDay(new Date());
  const todayDate = parseIsoDay(todayIso);

  const [viewMode, setViewMode] = useState('month');
  const [cursorYear, setCursorYear] = useState(todayDate.getFullYear());
  const [cursorMonth, setCursorMonth] = useState(todayDate.getMonth());
  const [selectedDay, setSelectedDay] = useState(todayIso);
  const [enabledKinds, setEnabledKinds] = useState({
    event: true,
    todo: true,
    interaction: true,
    reminder: true,
  });

  const filteredEntries = useMemo(
    () => (cal.entries || []).filter((e) => enabledKinds[e.kind]),
    [cal.entries, enabledKinds]
  );

  const byDay = useMemo(() => {
    const map = new Map();
    for (const e of filteredEntries) {
      if (!map.has(e.day)) map.set(e.day, []);
      map.get(e.day).push(e);
    }
    return map;
  }, [filteredEntries]);

  const monthCells = useMemo(() => buildMonthCells(cursorYear, cursorMonth), [cursorYear, cursorMonth]);
  const weekCells = useMemo(() => buildWeekCells(selectedDay), [selectedDay]);
  const selectedItems = byDay.get(selectedDay) || [];

  const goToday = () => {
    setCursorYear(todayDate.getFullYear());
    setCursorMonth(todayDate.getMonth());
    setSelectedDay(todayIso);
  };

  const stepPrev = () => {
    if (viewMode === 'week') {
      const d = parseIsoDay(selectedDay);
      d.setDate(d.getDate() - 7);
      setSelectedDay(toIsoDay(d));
      setCursorYear(d.getFullYear());
      setCursorMonth(d.getMonth());
      return;
    }
    const d = new Date(cursorYear, cursorMonth - 1, 1);
    setCursorYear(d.getFullYear());
    setCursorMonth(d.getMonth());
  };

  const stepNext = () => {
    if (viewMode === 'week') {
      const d = parseIsoDay(selectedDay);
      d.setDate(d.getDate() + 7);
      setSelectedDay(toIsoDay(d));
      setCursorYear(d.getFullYear());
      setCursorMonth(d.getMonth());
      return;
    }
    const d = new Date(cursorYear, cursorMonth + 1, 1);
    setCursorYear(d.getFullYear());
    setCursorMonth(d.getMonth());
  };

  const toggleKind = (k) => setEnabledKinds((prev) => ({ ...prev, [k]: !prev[k] }));

  return (
    <div className="space-y-4">
      {/* Google-Calendar-style Top Toolbar */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Button variant="outline" size="xs" onClick={goToday}>
            今天
          </Button>
          <div className="inline-flex items-center rounded-lg border border-zinc-200 dark:border-zinc-700 overflow-hidden">
            <button
              type="button"
              onClick={stepPrev}
              aria-label="上一周期"
              className="p-1.5 hover:bg-zinc-100 dark:hover:bg-zinc-800 cursor-pointer"
            >
              <ChevronLeft className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={stepNext}
              aria-label="下一周期"
              className="p-1.5 hover:bg-zinc-100 dark:hover:bg-zinc-800 cursor-pointer border-l border-zinc-200 dark:border-zinc-700"
            >
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>
          <h2 className="text-sm font-semibold text-zinc-900 dark:text-zinc-100 ml-1">
            {cursorYear}年 {cursorMonth + 1}月
          </h2>
          <Badge tone={cal.apple_status === 'ok' ? 'emerald' : 'neutral'}>
            Apple 日历 · {cal.apple_status === 'ok' ? '已同步' : cal.apple_status === 'empty' ? '无日程' : '只读'}
          </Badge>
        </div>

        <SubTabs
          active={viewMode}
          onChange={setViewMode}
          tabs={[
            { id: 'month', label: '月视图', icon: <CalendarIcon className="w-3.5 h-3.5" /> },
            { id: 'week', label: '周视图', icon: <Columns3 className="w-3.5 h-3.5" /> },
            { id: 'agenda', label: '日程流', icon: <List className="w-3.5 h-3.5" />, count: filteredEntries.length },
          ]}
        />
      </div>

      {/* Calendar Layer Filter Pills */}
      <div className="flex flex-wrap items-center gap-2">
        {Object.entries(KIND_META).map(([k, meta]) => {
          const on = enabledKinds[k];
          const count = (cal.entries || []).filter((e) => e.kind === k).length;
          return (
            <button
              key={k}
              type="button"
              onClick={() => toggleKind(k)}
              className={`px-2.5 py-1 rounded-full text-xs font-medium border inline-flex items-center gap-1.5 transition-all cursor-pointer ${
                on
                  ? meta.chip
                  : 'bg-zinc-100/60 dark:bg-zinc-900 text-zinc-400 border-zinc-200/70 dark:border-zinc-800 opacity-60'
              }`}
            >
              <span className={`w-2 h-2 rounded-full ${on ? meta.dot : 'bg-zinc-400'}`} />
              <span>{meta.label}</span>
              <span className="text-[10px] opacity-80">{count}</span>
            </button>
          );
        })}
      </div>

      {/* Main Content: Month Grid + Day Inspector */}
      {viewMode === 'month' && (
        <div className="grid grid-cols-1 xl:grid-cols-[1fr_290px] gap-4 items-start">
          <div className="rounded-2xl border border-zinc-200/80 dark:border-zinc-800 bg-white dark:bg-zinc-900 overflow-hidden">
            <div className="grid grid-cols-7 border-b border-zinc-200/80 dark:border-zinc-800 bg-zinc-50/70 dark:bg-zinc-950/50">
              {WEEKDAYS.map((w) => (
                <div key={w} className="py-2 text-center text-[11px] font-medium text-zinc-500">
                  {w}
                </div>
              ))}
            </div>
            <div className="grid grid-cols-7 divide-x divide-y divide-zinc-100 dark:divide-zinc-800/80">
              {monthCells.map((cell) => {
                const items = byDay.get(cell.iso) || [];
                const isToday = cell.iso === todayIso;
                const isSel = cell.iso === selectedDay;
                return (
                  <button
                    key={cell.iso}
                    type="button"
                    onClick={() => setSelectedDay(cell.iso)}
                    className={`min-h-[86px] p-1.5 text-left flex flex-col gap-1 transition-colors cursor-pointer ${
                      isSel
                        ? 'bg-emerald-50/70 dark:bg-emerald-950/30 ring-1 ring-inset ring-emerald-500/60'
                        : cell.inMonth
                          ? 'hover:bg-zinc-50 dark:hover:bg-zinc-800/40'
                          : 'bg-zinc-50/50 dark:bg-zinc-950/40 opacity-50'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span
                        className={`w-6 h-6 rounded-full text-[11px] font-semibold inline-flex items-center justify-center ${
                          isToday
                            ? 'bg-emerald-600 text-white'
                            : 'text-zinc-700 dark:text-zinc-300'
                        }`}
                      >
                        {cell.date.getDate()}
                      </span>
                      {items.length > 0 && (
                        <span className="text-[10px] text-zinc-400">{items.length}</span>
                      )}
                    </div>
                    <div className="space-y-0.5 w-full overflow-hidden">
                      {items.slice(0, 3).map((it) => {
                        const meta = KIND_META[it.kind] || KIND_META.event;
                        return (
                          <div
                            key={it.id}
                            className={`px-1.5 py-0.5 rounded text-[10px] truncate border ${meta.chip}`}
                          >
                            {it.title}
                          </div>
                        );
                      })}
                      {items.length > 3 && (
                        <div className="text-[10px] text-zinc-400 pl-1">+{items.length - 3} 更多</div>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Right-side Selected Day Inspector */}
          <Card
            title={selectedDay === todayIso ? `${selectedDay} · 今天` : selectedDay}
            badge={<Badge tone="neutral">{selectedItems.length} 项</Badge>}
            subtitle="当日活动、待办、值得记录的互动与提醒"
          >
            {selectedItems.length === 0 ? (
              <EmptyState text="这一天暂无记录的活动、待办或提醒。" />
            ) : (
              <div className="space-y-2.5">
                {selectedItems.map((it) => {
                  const meta = KIND_META[it.kind] || KIND_META.event;
                  const Icon = meta.icon;
                  return (
                    <div
                      key={it.id}
                      className="p-3 rounded-xl border border-zinc-200/80 dark:border-zinc-800 bg-zinc-50/50 dark:bg-zinc-950/30 space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <Badge tone={meta.tone}>
                          <Icon className="w-3 h-3" />
                          {it.source}
                        </Badge>
                        <span className="text-[11px] font-mono text-zinc-400">{it.time}</span>
                      </div>
                      <div className="text-xs font-semibold text-zinc-900 dark:text-zinc-100">{it.title}</div>
                      {it.detail && (
                        <p className="text-[11px] text-zinc-500 dark:text-zinc-400 leading-relaxed">{it.detail}</p>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </Card>
        </div>
      )}

      {/* Week View */}
      {viewMode === 'week' && (
        <div className="grid grid-cols-1 md:grid-cols-7 gap-2.5">
          {weekCells.map((cell, idx) => {
            const items = byDay.get(cell.iso) || [];
            const isToday = cell.iso === todayIso;
            return (
              <div
                key={cell.iso}
                onClick={() => setSelectedDay(cell.iso)}
                className={`rounded-2xl border p-3 min-h-[260px] flex flex-col gap-2 cursor-pointer transition-colors ${
                  isToday
                    ? 'border-emerald-500/70 bg-emerald-50/30 dark:bg-emerald-950/20'
                    : 'border-zinc-200/80 dark:border-zinc-800 bg-white dark:bg-zinc-900'
                }`}
              >
                <div className="flex items-center justify-between border-b border-zinc-100 dark:border-zinc-800 pb-2">
                  <span className="text-[11px] text-zinc-500">{WEEKDAYS[idx]}</span>
                  <span
                    className={`w-6 h-6 rounded-full text-xs font-semibold inline-flex items-center justify-center ${
                      isToday ? 'bg-emerald-600 text-white' : 'text-zinc-800 dark:text-zinc-200'
                    }`}
                  >
                    {cell.date.getDate()}
                  </span>
                </div>
                <div className="space-y-1.5 flex-1">
                  {items.length === 0 ? (
                    <div className="text-[11px] text-zinc-400 text-center pt-6">空闲</div>
                  ) : (
                    items.map((it) => {
                      const meta = KIND_META[it.kind] || KIND_META.event;
                      return (
                        <div key={it.id} className={`p-2 rounded-lg border text-[11px] space-y-0.5 ${meta.chip}`}>
                          <div className="font-mono text-[10px] opacity-80">{it.time}</div>
                          <div className="font-medium leading-snug">{it.title}</div>
                        </div>
                      );
                    })
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Agenda List View */}
      {viewMode === 'agenda' && (
        <Card title="日程与记录流" subtitle="按日期聚合展示近期活动、待办、互动摘要与提醒事项。">
          {filteredEntries.length === 0 ? (
            <EmptyState text="当前筛选条件下暂无日程与记录。" />
          ) : (
            <div className="divide-y divide-zinc-100 dark:divide-zinc-800">
              {Array.from(byDay.entries())
                .sort((a, b) => (a[0] < b[0] ? 1 : -1))
                .map(([dayStr, items]) => (
                  <div key={dayStr} className="py-3 grid grid-cols-1 sm:grid-cols-[120px_1fr] gap-2">
                    <div className="text-xs font-semibold text-zinc-800 dark:text-zinc-200 font-mono">
                      {dayStr}
                      {dayStr === todayIso && (
                        <Badge tone="emerald" className="ml-1.5">今天</Badge>
                      )}
                    </div>
                    <div className="space-y-2">
                      {items.map((it) => {
                        const meta = KIND_META[it.kind] || KIND_META.event;
                        return (
                          <div
                            key={it.id}
                            className="p-2.5 rounded-xl border border-zinc-200/70 dark:border-zinc-800 bg-zinc-50/40 dark:bg-zinc-950/30 flex items-start justify-between gap-3"
                          >
                            <div className="min-w-0">
                              <div className="flex items-center gap-2">
                                <Badge tone={meta.tone}>{it.source}</Badge>
                                <span className="text-xs font-semibold text-zinc-900 dark:text-zinc-100">
                                  {it.title}
                                </span>
                              </div>
                              {it.detail && (
                                <p className="text-[11px] text-zinc-500 mt-1">{it.detail}</p>
                              )}
                            </div>
                            <span className="text-[11px] font-mono text-zinc-400 shrink-0">{it.time}</span>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ))}
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
