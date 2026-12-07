import React, { useState, useEffect, useRef } from 'react';
import { Routes, Route, Navigate, useLocation } from 'react-router-dom';
import Sidebar from './components/Sidebar';
import Navbar from './components/Navbar';
import Landing from './pages/Landing';
import Agents from './pages/Agents';
import Playground from './pages/Playground';
import Knowledge from './pages/Knowledge';
import Integrations from './pages/Integrations';
import Settings from './pages/Settings';
import Profile from './pages/Profile';
import { AuthProvider } from './context/AuthContext';
import { WorkspaceProvider } from './context/WorkspaceContext';

const routeTitles = {
  '/agents': 'AI Chatbots',
  '/integrations': 'Integrations & API Script',
  '/settings': 'System Settings',
  '/profile': 'Profile',
};

function Shell() {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const location = useLocation();
  const prevIsPlaygroundRef = useRef(null);
  const isPlayground = location.pathname.includes('/playground');

  // Auto-collapse the sidebar on the Agent Playground, auto-expand elsewhere.
  // The rule only runs when the playground-ness of the route changes (or on
  // first load), so a manual toggle is not overridden until the next route change.
  useEffect(() => {
    if (prevIsPlaygroundRef.current === null || prevIsPlaygroundRef.current !== isPlayground) {
      setSidebarCollapsed(isPlayground);
    }
    prevIsPlaygroundRef.current = isPlayground;
  }, [location.pathname, isPlayground]);

  const title = routeTitles[location.pathname] || (location.pathname.startsWith('/agents/') && location.pathname.includes('/playground') ? 'Agent Playground' : location.pathname.includes('/knowledge') ? 'Knowledge Base' : 'RAG AI Agent');

  return (
    <div className="min-h-screen bg-[#F7F9FB] flex">
      <Sidebar isOpen={sidebarOpen} onClose={() => setSidebarOpen(false)} collapsed={sidebarCollapsed} />
      <div className={`flex-1 flex flex-col min-w-0 ${sidebarCollapsed ? 'md:pl-16' : 'md:pl-64'}`}>
        <Navbar
          title={title}
          onToggleSidebar={() => setSidebarOpen(!sidebarOpen)}
          onToggleCollapse={() => setSidebarCollapsed((c) => !c)}
          collapsed={sidebarCollapsed}
        />
        {/* Playground uses the full available width (no centered max-width),
            other pages keep the centered reading width. */}
        <main className={`flex-1 w-full ${isPlayground ? 'px-4 md:px-6 pt-4 pb-2' : 'p-4 sm:p-8 max-w-7xl mx-auto'}`}>
          <Routes>
            <Route path="/agents" element={<Agents />} />
            <Route path="/agents/:agentId/playground" element={<Playground />} />
            <Route path="/agents/:agentId/knowledge" element={<Knowledge />} />
            <Route path="/integrations" element={<Integrations />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/profile" element={<Profile />} />
            <Route path="*" element={<Navigate to="/agents" replace />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <WorkspaceProvider>
        <Routes>
          {/* Public landing page, rendered without the app sidebar and navbar. */}
          <Route path="/" element={<Landing />} />
          <Route path="/*" element={<Shell />} />
        </Routes>
      </WorkspaceProvider>
    </AuthProvider>
  );
}
