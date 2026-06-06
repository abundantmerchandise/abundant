import React, { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Search as SearchIcon, ArrowRight, Loader2 } from 'lucide-react';
import { api, formatPrice } from '@/lib/api';
import { NAV } from '@/constants/testIds';

/**
 * Lightweight autocomplete dropdown for the navbar search.
 * Fetches /api/products?q=<query>&page_size=6 with 250ms debounce.
 * Clicking a result navigates to PDP; "See all" goes to /shop?q=<query>.
 */
export const SearchAutocomplete = ({ query, open, onSelect, onClose, anchorClassName = '' }) => {
  const [results, setResults] = useState([]);
  const [loading, setLoading] = useState(false);
  const [activeIdx, setActiveIdx] = useState(-1);
  const debounceRef = useRef(null);

  // Render-time reset when query changes (avoids set-state-in-effect)
  const [lastTrigger, setLastTrigger] = useState('');
  const trigger = `${open ? '1' : '0'}|${query || ''}`;
  if (trigger !== lastTrigger) {
    setLastTrigger(trigger);
    const q = (query || '').trim();
    if (!open || q.length < 2) {
      if (results.length) setResults([]);
      if (loading) setLoading(false);
    } else {
      if (!loading) setLoading(true);
    }
  }

  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current);
    const q = (query || '').trim();
    if (!open || q.length < 2) return;
    debounceRef.current = setTimeout(() => {
      api.get('/products', { params: { q, page_size: 6, sort: 'popular' } })
        .then((r) => { setResults(r.data?.items || []); })
        .catch(() => { setResults([]); })
        .finally(() => { setLoading(false); });
    }, 250);
    return () => { if (debounceRef.current) clearTimeout(debounceRef.current); };
  }, [query, open]);

  // Reset active index when result list changes
  const resultsKey = results.map((r) => r.id).join('|');
  const [lastResultsKey, setLastResultsKey] = useState('');
  if (resultsKey !== lastResultsKey) {
    setLastResultsKey(resultsKey);
    if (activeIdx !== -1) setActiveIdx(-1);
  }

  if (!open || (query || '').trim().length < 2) return null;

  return (
    <div
      data-testid={NAV.searchDropdown}
      className={`absolute left-0 right-0 top-full mt-1 bg-white border border-ink-200 rounded-md shadow-xl z-50 overflow-hidden ${anchorClassName}`}
      onMouseDown={(e) => e.preventDefault()}
    >
      {loading && (
        <div data-testid={NAV.searchLoading} className="flex items-center gap-2 px-4 py-3 text-sm text-ink-500">
          <Loader2 className="w-4 h-4 animate-spin text-brand" /> Searching…
        </div>
      )}
      {!loading && results.length === 0 && (
        <div className="px-4 py-4 text-sm text-ink-500">
          No matches for <span className="font-semibold text-ink-900">&ldquo;{query}&rdquo;</span>.
        </div>
      )}
      {!loading && results.length > 0 && (
        <ul role="listbox" className="max-h-[420px] overflow-y-auto">
          {results.map((p, i) => {
            const img = p.images?.[0] || 'https://placehold.co/80x80?text=No+Image';
            const onSale = !!p.sale_price && p.sale_price < p.price;
            const price = onSale ? p.sale_price : p.price;
            return (
              <li key={p.id} role="option" aria-selected={i === activeIdx}>
                <Link
                  to={`/product/${p.id}`}
                  data-testid={NAV.searchResultItem}
                  onClick={() => { onSelect?.(p); onClose?.(); }}
                  onMouseEnter={() => setActiveIdx(i)}
                  className={`flex items-center gap-3 px-3 py-2.5 hover:bg-brand-50 transition-colors ${i === activeIdx ? 'bg-brand-50' : ''}`}
                >
                  <img src={img} alt="" className="w-12 h-12 object-cover rounded border border-ink-100 flex-shrink-0" />
                  <div className="min-w-0 flex-1">
                    {p.brand && <p className="text-[10px] uppercase tracking-widest text-ink-500 font-semibold">{p.brand}</p>}
                    <p className="text-sm text-ink-900 font-medium truncate">{p.title}</p>
                    <p className="text-xs">
                      <span className={`font-bold ${onSale ? 'text-red-600' : 'text-ink-900'}`}>{formatPrice(price)}</span>
                      {onSale && <span className="text-ink-400 line-through ml-1.5">{formatPrice(p.price)}</span>}
                    </p>
                  </div>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
      {!loading && (query || '').trim() && (
        <Link
          to={`/shop?q=${encodeURIComponent(query.trim())}`}
          data-testid={NAV.searchSeeAll}
          onClick={() => onClose?.()}
          className="flex items-center justify-between px-4 py-2.5 border-t border-ink-100 bg-ink-50/40 text-sm font-semibold text-brand hover:bg-brand-50 transition-colors"
        >
          <span className="inline-flex items-center gap-2"><SearchIcon className="w-4 h-4" strokeWidth={1.75} /> See all results for &ldquo;{query.trim()}&rdquo;</span>
          <ArrowRight className="w-4 h-4" strokeWidth={1.75} />
        </Link>
      )}
    </div>
  );
};
