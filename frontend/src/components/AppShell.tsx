'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import type { ReactNode } from 'react';

type Props = {
  children: ReactNode;
};

function navLinkClass(active: boolean): string {
  if (active) {
    return 'px-2.5 py-1 rounded border border-violet-600/40 bg-violet-600/20 text-violet-200 text-xs';
  }
  return 'px-2.5 py-1 rounded border border-slate-700 bg-slate-900 text-slate-300 text-xs hover:bg-slate-800 transition';
}

export default function AppShell({ children }: Props) {
  const pathname = usePathname();
  const router = useRouter();

  const onDbEntries = () => {
    if (pathname === '/') {
      window.dispatchEvent(new Event('open-db-entries'));
      return;
    }
    router.push('/?panel=db');
  };

  return (
    <div className="min-h-screen bg-gray-950 text-slate-200 font-mono">
      <header className="fixed top-0 inset-x-0 z-40 h-12 border-b border-slate-800 bg-gray-950/95 backdrop-blur">
        <div className="h-full max-w-7xl mx-auto px-4 flex items-center justify-between">
          <div className="text-xs font-semibold text-white tracking-wide">AI Chain Contract</div>
          <nav className="md:hidden flex items-center gap-1">
            <Link href="/" className={navLinkClass(pathname === '/')}>
              Home
            </Link>
            <button
              onClick={onDbEntries}
              className="px-2.5 py-1 rounded border border-cyan-600/40 bg-cyan-600/10 text-cyan-300 text-xs hover:bg-cyan-600/20 transition"
            >
              DB Entries
            </button>
            <Link href="/contracts" className={navLinkClass(pathname.startsWith('/contracts'))}>
              Lab
            </Link>
          </nav>
          <div className="hidden md:block text-[11px] text-slate-500">Body-only route changes</div>
        </div>
      </header>

      <aside className="hidden md:block fixed left-0 top-12 bottom-7 w-56 border-r border-slate-800 bg-slate-950/90">
        <div className="p-3">
          <div className="text-[11px] uppercase tracking-wide text-slate-500 mb-2">Menu</div>
          <div className="space-y-1.5">
            <Link href="/" className={`block ${navLinkClass(pathname === '/')}`}>
              Home
            </Link>
            <button
              onClick={onDbEntries}
              className="w-full text-left px-2.5 py-1 rounded border border-cyan-600/40 bg-cyan-600/10 text-cyan-300 text-xs hover:bg-cyan-600/20 transition"
            >
              DB Entries
            </button>
            <Link
              href="/contracts"
              className={`block ${navLinkClass(pathname.startsWith('/contracts'))}`}
            >
              Contracts Lab
            </Link>
          </div>
        </div>
      </aside>

      <main className="pt-12 pb-7 md:pl-56">{children}</main>

      <footer className="fixed bottom-0 inset-x-0 h-7 border-t border-slate-900/80 bg-gray-950/95">
        <div className="h-full max-w-7xl mx-auto px-4 flex items-center justify-between text-[10px] text-slate-600">
          <span>AI Chain Contract</span>
          <a
            href="http://localhost:8000/docs"
            target="_blank"
            rel="noreferrer"
            className="text-slate-400 hover:text-violet-400 transition"
          >
            API Docs
          </a>
        </div>
      </footer>
    </div>
  );
}
