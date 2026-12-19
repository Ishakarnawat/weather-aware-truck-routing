import { useEffect, useRef, useState } from 'react';
import { Loader2, MapPin, X } from 'lucide-react';
import { fetchAutocomplete } from '../lib/api';
import type { PlaceSuggestion } from '../types/weatherRoute';

interface PlaceAutocompleteInputProps {
  id: string;
  label: string;
  placeholder: string;
  value: string;
  onChange: (text: string, coords?: { lat: number; lng: number }) => void;
  disabled?: boolean;
}

export function PlaceAutocompleteInput({
  id,
  label,
  placeholder,
  value,
  onChange,
  disabled,
}: PlaceAutocompleteInputProps) {
  const [suggestions, setSuggestions] = useState<PlaceSuggestion[]>([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const suppressNextFetchRef = useRef(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  useEffect(() => {
    if (suppressNextFetchRef.current) {
      suppressNextFetchRef.current = false;
      return;
    }
    const q = value.trim();
    if (q.length < 2) {
      return;
    }

    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      setLoading(true);
      fetchAutocomplete(q, controller.signal)
        .then((items) => {
          setSuggestions(items);
          setOpen(items.length > 0);
        })
        .catch(() => {
          if (!controller.signal.aborted) {
            setSuggestions([]);
            setOpen(false);
          }
        })
        .finally(() => {
          if (!controller.signal.aborted) setLoading(false);
        });
    }, 260);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [value]);

  const handleSelect = (item: PlaceSuggestion) => {
    suppressNextFetchRef.current = true;
    setOpen(false);
    setSuggestions([]);
    onChange(item.label, { lat: item.lat, lng: item.lng });
  };

  return (
    <div ref={containerRef} className="relative">
      <label htmlFor={id} className="block text-xs font-semibold text-[#102A43] mb-1">
        {label}
      </label>
      <div className="relative">
        <MapPin className="w-4 h-4 text-[#087F8C] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
        <input
          id={id}
          type="text"
          value={value}
          disabled={disabled}
          autoComplete="off"
          placeholder={placeholder}
          onFocus={() => {
            if (suggestions.length > 0) setOpen(true);
          }}
          onChange={(e) => {
            const next = e.target.value;
            if (next.trim().length < 2) {
              setSuggestions([]);
              setOpen(false);
            }
            onChange(next, undefined);
          }}
          className="w-full pl-9 pr-8 py-2 text-sm bg-white border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#087F8C]/30 focus:border-[#087F8C] disabled:bg-slate-100"
        />
        {loading && (
          <Loader2 className="w-4 h-4 text-slate-400 animate-spin absolute right-2.5 top-1/2 -translate-y-1/2" />
        )}
        {!loading && value && !disabled && (
          <button
            type="button"
            aria-label={`Clear ${label}`}
            onClick={() => {
              setSuggestions([]);
              setOpen(false);
              onChange('', undefined);
            }}
            className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        )}
      </div>

      {open && suggestions.length > 0 && (
        <ul
          role="listbox"
          className="absolute z-30 mt-1 w-full bg-white border border-slate-200 rounded-lg shadow-lg max-h-52 overflow-y-auto divide-y divide-slate-100"
        >
          {suggestions.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                onClick={() => handleSelect(item)}
                className="w-full text-left px-3 py-2 text-xs hover:bg-[#F5F8FC] focus:bg-[#F5F8FC] focus:outline-none"
              >
                <div className="font-medium text-[#102A43] truncate">{item.title}</div>
                {item.label !== item.title && (
                  <div className="text-slate-500 truncate">{item.label}</div>
                )}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
