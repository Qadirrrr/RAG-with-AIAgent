import React from 'react';
import { Menu, PanelLeftClose, PanelLeftOpen } from 'lucide-react';

export default function Navbar({ onToggleSidebar, onToggleCollapse, collapsed, title }) {
  return (
    <header className="h-16 bg-white border-b border-slate-200 sticky top-0 z-30 flex items-center justify-between px-4 sm:px-8">
      <div className="flex items-center space-x-4">
        <button onClick={onToggleSidebar} className="p-2 rounded-lg text-slate-500 hover:text-slate-700 hover:bg-slate-100 md:hidden" aria-label="Toggle Navigation">
          <Menu className="w-5 h-5" />
        </button>
        <button
          onClick={onToggleCollapse}
          className="hidden md:flex p-2 rounded-lg text-slate-500 hover:text-slate-700 hover:bg-slate-100"
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        >
          {collapsed ? <PanelLeftOpen className="w-5 h-5" /> : <PanelLeftClose className="w-5 h-5" />}
        </button>
        <h1 className="text-lg font-semibold text-slate-800 tracking-tight truncate">{title}</h1>
      </div>
    </header>
  );
}
