import React from 'react';
import { Link } from 'react-router-dom';
import { Menu, PanelLeftClose, PanelLeftOpen, Files } from 'lucide-react';

export default function Navbar({ onToggleSidebar, onToggleCollapse, collapsed, title, playgroundHeader }) {
  return (
    <header className="h-16 bg-white border-b border-slate-200 sticky top-0 z-30 flex items-center justify-between px-4 sm:px-8">
      <div className="flex items-center space-x-4 min-w-0">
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
      {/* On the Playground the chatbot's Knowledge lives here in the top bar. */}
      {playgroundHeader?.agentId && (
        <Link
          to={`/agents/${playgroundHeader.agentId}/knowledge`}
          className="shrink-0 inline-flex items-center gap-2 bg-white border border-slate-200 text-slate-700 font-semibold px-3.5 py-2 rounded-xl text-sm hover:bg-slate-50 transition-colors"
        >
          <Files className="w-4 h-4" /> Knowledge
        </Link>
      )}
    </header>
  );
}
