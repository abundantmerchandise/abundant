import React, { useState } from 'react';
import { Search, CheckCircle2, Package, Truck, MapPin, Home as HomeIcon, Clock } from 'lucide-react';
import { toast } from 'sonner';

const STEPS = [
  { id: 1, icon: CheckCircle2, label: 'Order Placed', sub: 'We got your order' },
  { id: 2, icon: Package, label: 'Processing', sub: 'Picking & packing' },
  { id: 3, icon: Truck, label: 'Shipped', sub: 'On the way' },
  { id: 4, icon: MapPin, label: 'Out for Delivery', sub: 'Arriving today' },
  { id: 5, icon: HomeIcon, label: 'Delivered', sub: 'Enjoy your order!' },
];

const Track = () => {
  const [orderNumber, setOrderNumber] = useState('');
  const [email, setEmail] = useState('');
  const [result, setResult] = useState(null);

  const submit = (e) => {
    e.preventDefault();
    if (!orderNumber || !email) {
      toast.error('Please enter both your order number and email');
      return;
    }
    // Mock — generate a deterministic step (3 = Shipped) so the timeline always has something to show
    const status = 3;
    const placed = new Date();
    placed.setDate(placed.getDate() - 3);
    const eta = new Date();
    eta.setDate(eta.getDate() + 2);
    setResult({
      orderNumber: orderNumber.toUpperCase(),
      email,
      currentStep: status,
      placedAt: placed.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }),
      eta: eta.toLocaleDateString('en-US', { weekday: 'long', month: 'short', day: 'numeric' }),
      carrier: 'USPS Priority',
      tracking: 'AM' + Math.random().toString(36).slice(2, 12).toUpperCase(),
    });
  };

  return (
    <div data-testid="track-page" className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-12 md:py-16">
      <div className="text-center mb-10">
        <p className="text-xs font-bold uppercase tracking-widest text-brand">Order tracking</p>
        <h1 className="mt-2 font-heading text-3xl md:text-4xl font-bold text-ink-900">Where&apos;s my order?</h1>
        <p className="mt-3 text-ink-600">Enter your order number and email to get a live status.</p>
      </div>

      <form onSubmit={submit} className="bg-white border border-ink-200 rounded-xl p-6 md:p-8 grid grid-cols-1 md:grid-cols-5 gap-4 items-end">
        <div className="md:col-span-2">
          <label className="block text-xs font-semibold text-ink-700 mb-1">Order number</label>
          <input
            data-testid="track-order-input"
            value={orderNumber}
            onChange={(e) => setOrderNumber(e.target.value)}
            placeholder="AM-XXXXXX"
            className="w-full h-11 px-3 text-sm bg-white border border-ink-300 rounded-md focus:outline-none focus:ring-2 focus:ring-brand/20 focus:border-brand font-mono"
          />
        </div>
        <div className="md:col-span-2">
          <label className="block text-xs font-semibold text-ink-700 mb-1">Email used at checkout</label>
          <input
            data-testid="track-email-input"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@example.com"
            className="w-full h-11 px-3 text-sm bg-white border border-ink-300 rounded-md focus:outline-none focus:ring-2 focus:ring-brand/20 focus:border-brand"
          />
        </div>
        <button
          data-testid="track-submit"
          type="submit"
          className="h-11 inline-flex items-center justify-center gap-1.5 bg-brand hover:bg-brand-600 text-white font-semibold rounded-md text-sm transition-colors"
        >
          <Search className="w-4 h-4" strokeWidth={1.75} /> Track
        </button>
      </form>

      {result && (
        <div data-testid="track-result" className="mt-8 bg-white border border-ink-200 rounded-xl p-6 md:p-8">
          <div className="flex items-start justify-between gap-4 flex-wrap mb-6">
            <div>
              <p className="text-[11px] font-bold uppercase tracking-widest text-ink-500">Order</p>
              <p className="font-heading text-xl font-bold text-ink-900 mt-0.5">#{result.orderNumber}</p>
              <p className="text-xs text-ink-500 mt-0.5">Placed {result.placedAt} · {result.carrier} · {result.tracking}</p>
            </div>
            <div className="text-right">
              <p className="text-[11px] font-bold uppercase tracking-widest text-emerald-600">Estimated delivery</p>
              <p className="font-heading text-lg font-bold text-ink-900 mt-0.5">{result.eta}</p>
            </div>
          </div>

          {/* Timeline */}
          <div className="relative">
            {/* Mobile vertical */}
            <ol className="md:hidden space-y-4">
              {STEPS.map((s) => {
                const reached = s.id <= result.currentStep;
                return (
                  <li key={s.id} className="flex items-start gap-3">
                    <div className={`w-9 h-9 rounded-full flex items-center justify-center flex-shrink-0 ${reached ? 'bg-brand text-white' : 'bg-ink-100 text-ink-400'}`}>
                      <s.icon className="w-4 h-4" strokeWidth={1.75} />
                    </div>
                    <div className="pt-1">
                      <p className={`text-sm font-semibold ${reached ? 'text-ink-900' : 'text-ink-400'}`}>{s.label}</p>
                      <p className="text-xs text-ink-500">{s.sub}</p>
                    </div>
                  </li>
                );
              })}
            </ol>

            {/* Desktop horizontal */}
            <ol className="hidden md:flex items-start justify-between relative">
              <div className="absolute left-0 right-0 top-5 h-0.5 bg-ink-200 -z-0" />
              <div className="absolute left-0 top-5 h-0.5 bg-brand -z-0 transition-all duration-500" style={{ width: `${((result.currentStep - 1) / (STEPS.length - 1)) * 100}%` }} />
              {STEPS.map((s) => {
                const reached = s.id <= result.currentStep;
                return (
                  <li key={s.id} className="relative z-10 flex flex-col items-center text-center flex-1 px-1">
                    <div className={`w-10 h-10 rounded-full flex items-center justify-center transition-colors ${reached ? 'bg-brand text-white' : 'bg-white border-2 border-ink-200 text-ink-400'}`}>
                      <s.icon className="w-5 h-5" strokeWidth={1.75} />
                    </div>
                    <p className={`mt-3 text-xs font-semibold ${reached ? 'text-ink-900' : 'text-ink-400'}`}>{s.label}</p>
                    <p className="text-[10px] text-ink-500 mt-0.5 max-w-[120px]">{s.sub}</p>
                  </li>
                );
              })}
            </ol>
          </div>

          {/* Update note */}
          <div className="mt-8 p-4 bg-brand/5 border border-brand/20 rounded-md flex items-start gap-3">
            <Clock className="w-5 h-5 text-brand flex-shrink-0 mt-0.5" strokeWidth={1.75} />
            <div>
              <p className="text-sm font-semibold text-ink-900">Latest update</p>
              <p className="text-xs text-ink-600 mt-0.5">Your package departed our warehouse and is on its way. You&apos;ll get a notification once it&apos;s out for delivery.</p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default Track;
