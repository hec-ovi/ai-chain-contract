'use client';

export interface PipelineEvent {
  type: string;
  agent?: string;
  iteration?: number;
  message?: string;
  data?: Record<string, unknown>;
}

interface Props {
  events: PipelineEvent[];
  running: boolean;
}

const AGENT_ICON: Record<string, string> = {
  generator: '⚡',
  reviewer: '🔍',
  validator: '🔨',
};

const AGENT_LABEL: Record<string, string> = {
  generator: 'Generator',
  reviewer: 'Reviewer',
  validator: 'Validator',
};

function Spinner() {
  return (
    <span className="inline-block w-3 h-3 border-2 border-violet-400 border-t-transparent rounded-full animate-spin" />
  );
}

export default function PipelineStatus({ events, running }: Props) {
  if (events.length === 0 && !running) return null;

  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900/60 overflow-hidden">
      {/* Terminal header */}
      <div className="flex items-center gap-2 px-4 py-2 border-b border-slate-800 bg-slate-900">
        <span className="w-3 h-3 rounded-full bg-red-500/70" />
        <span className="w-3 h-3 rounded-full bg-yellow-500/70" />
        <span className="w-3 h-3 rounded-full bg-green-500/70" />
        <span className="ml-2 text-xs text-slate-500 font-mono">pipeline.log</span>
      </div>

      <div className="p-4 space-y-1 max-h-72 overflow-y-auto font-mono text-sm">
        {events.map((ev, i) => {
          if (ev.type === 'stream_end') return null;

          const icon = ev.agent ? AGENT_ICON[ev.agent] ?? '▸' : '▸';
          const label = ev.agent ? AGENT_LABEL[ev.agent] : null;

          if (ev.type === 'agent_start') {
            return (
              <div key={i} className="flex items-center gap-2 text-slate-300">
                <span>{icon}</span>
                {label && (
                  <span className="text-violet-400 font-semibold">{label}</span>
                )}
                <span className="text-slate-400">{ev.message}</span>
                <Spinner />
              </div>
            );
          }

          if (ev.type === 'contract_created') {
            return (
              <div key={i} className="flex items-center gap-2 text-cyan-300">
                <span>🗂️</span>
                <span>Saved entry created</span>
              </div>
            );
          }

          if (ev.type === 'agent_done') {
            const d = ev.data ?? {};
            let detail = '';
            if (ev.agent === 'reviewer') {
              detail = (d.approved as boolean)
                ? '✅ approved'
                : `❌ rejected — ${d.feedback as string}`;
            } else if (ev.agent === 'validator') {
              detail = (d.valid as boolean)
                ? '✅ compiled OK'
                : `❌ ${(d.errors as string[])?.join('; ').slice(0, 120)}`;
            } else if (ev.agent === 'generator') {
              detail = `${d.contract_name as string}`;
            }
            return (
              <div key={i} className="flex items-center gap-2">
                <span>{icon}</span>
                {label && (
                  <span className="text-violet-400 font-semibold">{label}</span>
                )}
                <span className="text-slate-300">{detail}</span>
              </div>
            );
          }

          if (ev.type === 'agent_error') {
            return (
              <div key={i} className="flex gap-2 text-red-400">
                <span>⚠</span>
                <span>{ev.message}</span>
              </div>
            );
          }

          if (ev.type === 'iteration_retry') {
            return (
              <div key={i} className="text-yellow-400 flex gap-2">
                <span>↻</span>
                <span>{ev.message}</span>
              </div>
            );
          }

          if (ev.type === 'pipeline_complete') {
            return (
              <div key={i} className="text-green-400 font-semibold flex gap-2 mt-2">
                <span>✓</span>
                <span>Pipeline complete — contract ready</span>
              </div>
            );
          }

          if (ev.type === 'pipeline_failed') {
            return (
              <div key={i} className="text-red-400 font-semibold flex gap-2 mt-2">
                <span>✗</span>
                <span>{(ev.data?.message as string) ?? 'Pipeline failed'}</span>
              </div>
            );
          }

          return null;
        })}
        {running && events.length === 0 && (
          <div className="flex items-center gap-2 text-slate-400">
            <Spinner />
            <span>Starting pipeline…</span>
          </div>
        )}
      </div>
    </div>
  );
}
