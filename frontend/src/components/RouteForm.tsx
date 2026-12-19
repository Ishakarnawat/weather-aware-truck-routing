import { useState, type FormEvent } from 'react';
import { CalendarClock, Loader2, Navigation, Scale } from 'lucide-react';
import type { PlanRequestPayload } from '../types/weatherRoute';
import { PlaceAutocompleteInput } from './PlaceAutocompleteInput';

interface RouteFormProps {
  loading: boolean;
  onSubmit: (payload: PlanRequestPayload) => void;
  resolvedOrigin?: { label: string; lat: number; lng: number; is_broad_region?: boolean; place_type?: string } | null;
  resolvedDestination?: { label: string; lat: number; lng: number; is_broad_region?: boolean; place_type?: string } | null;
}

function getDefaultDepartureLocal(): string {
  const d = new Date(Date.now() + 60 * 60 * 1000);
  d.setMinutes(0, 0, 0);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function RouteForm({
  loading,
  onSubmit,
  resolvedOrigin,
  resolvedDestination,
}: RouteFormProps) {
  const [origin, setOrigin] = useState('');
  const [originCoords, setOriginCoords] = useState<{ lat: number; lng: number } | undefined>();
  const [destination, setDestination] = useState('');
  const [destCoords, setDestCoords] = useState<{ lat: number; lng: number } | undefined>();
  const [departureLocal, setDepartureLocal] = useState(getDefaultDepartureLocal);
  const [loadWeight, setLoadWeight] = useState('28000');
  const [intervalMiles, setIntervalMiles] = useState<10 | 25 | 50>(25);
  const [validationError, setValidationError] = useState<string | null>(null);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setValidationError(null);

    if (!origin.trim() || !destination.trim()) {
      setValidationError('Please enter both an origin and a destination.');
      return;
    }

    const depDate = new Date(departureLocal);
    if (Number.isNaN(depDate.getTime())) {
      setValidationError('Please enter a valid departure date and time.');
      return;
    }

    const nowMs = Date.now();
    if (depDate.getTime() < nowMs - 5 * 60 * 1000) {
      setValidationError('Departure time cannot be in the past.');
      return;
    }
    if (depDate.getTime() > nowMs + 7 * 24 * 60 * 60 * 1000) {
      setValidationError('Departure time must be within the 7-day forecast window.');
      return;
    }

    const weightNum = Number(loadWeight);
    if (!Number.isFinite(weightNum) || weightNum <= 0 || weightNum > 200000) {
      setValidationError('Load weight must be a positive number (1 to 200,000 lb).');
      return;
    }

    onSubmit({
      origin: origin.trim(),
      destination: destination.trim(),
      ...(originCoords ? { origin_lat: originCoords.lat, origin_lng: originCoords.lng } : {}),
      ...(destCoords ? { destination_lat: destCoords.lat, destination_lng: destCoords.lng } : {}),
      departure_time: `${departureLocal}:00`,
      departure_is_origin_local: true,
      load_weight_lb: weightNum,
      sampling_interval_miles: intervalMiles,
    });
  };

  return (
    <form onSubmit={handleSubmit} className="bg-white rounded-xl shadow-sm border border-slate-200/80 p-4 space-y-3.5">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold text-[#102A43] flex items-center gap-2">
          <Navigation className="w-4 h-4 text-[#087F8C]" />
          Route &amp; Load Parameters
        </h2>
        <span className="text-[11px] text-slate-500">Empty truck: 35,000 lb</span>
      </div>

      <PlaceAutocompleteInput
        id="origin-input"
        label="Origin"
        placeholder="e.g. Chicago, IL"
        value={origin}
        disabled={loading}
        onChange={(text, coords) => {
          setOrigin(text);
          setOriginCoords(coords);
        }}
      />
      {resolvedOrigin && (
        <div className="text-[11px] text-slate-500 flex flex-wrap items-center gap-1.5 -mt-2 px-1">
          <span className="truncate">
            Resolved: {resolvedOrigin.label} ({resolvedOrigin.lat.toFixed(3)}, {resolvedOrigin.lng.toFixed(3)})
          </span>
          {resolvedOrigin.is_broad_region && (
            <span className="px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 font-medium">
              Broad region — enter a city
            </span>
          )}
        </div>
      )}

      <PlaceAutocompleteInput
        id="destination-input"
        label="Destination"
        placeholder="e.g. Des Moines, IA"
        value={destination}
        disabled={loading}
        onChange={(text, coords) => {
          setDestination(text);
          setDestCoords(coords);
        }}
      />
      {resolvedDestination && (
        <div className="text-[11px] text-slate-500 flex flex-wrap items-center gap-1.5 -mt-2 px-1">
          <span className="truncate">
            Resolved: {resolvedDestination.label} ({resolvedDestination.lat.toFixed(3)}, {resolvedDestination.lng.toFixed(3)})
          </span>
          {resolvedDestination.is_broad_region && (
            <span className="px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 font-medium">
              Broad region — enter a city
            </span>
          )}
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="departure-input" className="block text-xs font-semibold text-[#102A43] mb-1">
            Departure (Origin Local)
          </label>
          <div className="relative">
            <CalendarClock className="w-4 h-4 text-[#087F8C] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              id="departure-input"
              type="datetime-local"
              value={departureLocal}
              disabled={loading}
              onChange={(e) => setDepartureLocal(e.target.value)}
              className="w-full pl-8 pr-2 py-2 text-xs bg-white border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#087F8C]/30 focus:border-[#087F8C]"
            />
          </div>
        </div>

        <div>
          <label htmlFor="weight-input" className="block text-xs font-semibold text-[#102A43] mb-1">
            Load Weight (lb)
          </label>
          <div className="relative">
            <Scale className="w-4 h-4 text-[#087F8C] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              id="weight-input"
              type="number"
              min={1}
              max={200000}
              step={500}
              value={loadWeight}
              disabled={loading}
              onChange={(e) => setLoadWeight(e.target.value)}
              className="w-full pl-8 pr-2 py-2 text-xs bg-white border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#087F8C]/30 focus:border-[#087F8C]"
            />
          </div>
        </div>
      </div>

      <div>
        <span className="block text-xs font-semibold text-[#102A43] mb-1">
          Weather Sampling Interval
        </span>
        <div className="grid grid-cols-3 gap-2">
          {([10, 25, 50] as const).map((val) => {
            const active = intervalMiles === val;
            return (
              <button
                key={val}
                type="button"
                disabled={loading}
                onClick={() => setIntervalMiles(val)}
                className={`py-1.5 text-xs font-medium rounded-lg border transition-colors ${
                  active
                    ? 'bg-[#102A43] text-white border-[#102A43]'
                    : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'
                }`}
              >
                Every {val} mi
              </button>
            );
          })}
        </div>
      </div>

      {validationError && (
        <div className="text-xs text-rose-700 bg-rose-50 border border-rose-200 rounded-lg px-3 py-2">
          {validationError}
        </div>
      )}

      <button
        type="submit"
        disabled={loading}
        className="w-full py-2.5 px-4 rounded-lg bg-[#087F8C] hover:bg-[#066974] disabled:opacity-60 text-white text-sm font-semibold transition-colors flex items-center justify-center gap-2 cursor-pointer"
      >
        {loading ? (
          <>
            <Loader2 className="w-4 h-4 animate-spin" />
            Evaluating Routes &amp; Weather...
          </>
        ) : (
          'Find Safest Route'
        )}
      </button>
    </form>
  );
}
