import { useEffect, useState } from 'react';
import { Activity, CloudLightning, Truck } from 'lucide-react';
import { fetchHealth, type HealthResponse } from './lib/api';

type HealthState =
  | { status: 'loading'; slow: boolean }
  | { status: 'ready'; data: HealthResponse }
  | { status: 'error'; message: string };

export function App() {
  const [health, setHealth] = useState<HealthState>({ status: 'loading', slow: false });

  useEffect(() => {
    const controller = new AbortController();
    const slowTimer = window.setTimeout(() => {
      setHealth((prev) => (prev.status === 'loading' ? { status: 'loading', slow: true } : prev));
    }, 1500);

    fetchHealth(controller.signal)
      .then((data) => {
        window.clearTimeout(slowTimer);
        setHealth({ status: 'ready', data });
      })
      .catch((err: unknown) => {
        window.clearTimeout(slowTimer);
        if (controller.signal.aborted) return;
        const message = err instanceof Error ? err.message : 'Unable to reach API';
        setHealth({ status: 'error', message });
      });

    return () => {
      window.clearTimeout(slowTimer);
      controller.abort();
    };
  }, []);

  return (
    <div className="min-h-screen bg-[#F5F8FC] text-[#102A43] flex flex-col">
      <header className="bg-[#102A43] text-white px-6 py-3.5 shadow-sm flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className="bg-[#087F8C] p-1.5 rounded-lg">
            <Truck className="w-5 h-5 text-white" />
          </div>
          <div>
            <h1 className="text-lg font-semibold tracking-tight leading-tight">WeatherRoute</h1>
            <p className="text-xs text-slate-300">Weather-Aware Truck Route Planner</p>
          </div>
        </div>

        <div className="flex items-center gap-2 text-xs">
          {health.status === 'loading' && (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-700/80 text-slate-200">
              <Activity className="w-3.5 h-3.5 animate-pulse" />
              {health.slow ? 'Waking the server...' : 'Checking API...'}
            </span>
          )}
          {health.status === 'ready' && (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-900/60 text-emerald-200 border border-emerald-500/30">
              <span className="w-2 h-2 rounded-full bg-emerald-400" />
              API Online
            </span>
          )}
          {health.status === 'error' && (
            <span
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-rose-900/60 text-rose-200 border border-rose-500/30"
              title={health.message}
            >
              <span className="w-2 h-2 rounded-full bg-rose-400" />
              API Offline
            </span>
          )}
        </div>
      </header>

      <main className="flex-1 flex items-center justify-center p-6">
        <div className="max-w-lg w-full bg-white rounded-xl shadow-sm border border-slate-200/80 p-6 text-center space-y-3">
          <div className="mx-auto w-11 h-11 rounded-full bg-[#087F8C]/10 text-[#087F8C] flex items-center justify-center">
            <CloudLightning className="w-6 h-6" />
          </div>
          <h2 className="text-base font-semibold">Phase 1 Foundation Ready</h2>
          <p className="text-sm text-slate-600">
            Backend health check and CORS are configured. Risk engine, routing, weather, and interactive map will be wired in the next phases.
          </p>
        </div>
      </main>
    </div>
  );
}

export default App;
