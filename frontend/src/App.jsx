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
  const [playgroundHeader, setPlaygroundHeader] = useState(null); // { name, agentId } from the Playground
  const location = useLocation();
  const prevIsPlaygroundRef = useRef(null);
  const isPlayground = location.pathname.includes('/playground');

  // Auto-collapse the sidebar on the Playground, auto-expand elsewhere.
  // The rule only runs when the playground-ness of the route changes (or on
  // first load), so a manual toggle is not overridden until the next route change.
  useEffect(() => {
    if (prevIsPlaygroundRef.current === null || prevIsPlaygroundRef.current !== isPlayground) {
      setSidebarCollapsed(isPlayground);
    }
    prevIsPlaygroundRef.current = isPlayground;
    // Leaving the Playground clears the agent header from the Navbar.
    if (!isPlayground) setPlaygroundHeader(null);
  }, [location.pathname, isPlayground]);

  // On the Playground the Navbar shows the chatbot's name (once the
  // Playground reports it); everywhere else the usual route titles apply.
  const title = isPlayground
    ? (playgroundHeader?.name || '')
    : (routeTitles[location.pathname] || (location.pathname.includes('/knowledge') ? 'Knowledge Base' : 'RAG AI Agent'));

  return (
    <div className="min-h-screen bg-[#F7F9FB] flex">
      <Sidebar isOpen={sidebarOpen} onClose={() => setSidebarOpen(false)} collapsed={sidebarCollapsed} />
      <div className={`flex-1 flex flex-col min-w-0 ${sidebarCollapsed ? 'md:pl-16' : 'md:pl-64'}`}>
        <Navbar
          title={title}
          playgroundHeader={isPlayground ? playgroundHeader : null}
          onToggleSidebar={() => setSidebarOpen(!sidebarOpen)}
          onToggleCollapse={() => setSidebarCollapsed((c) => !c)}
          collapsed={sidebarCollapsed}
        />
        {/* Playground uses the full available width (no centered max-width),
            other pages keep the centered reading width. */}
        <main className={`flex-1 w-full ${isPlayground ? 'px-4 pt-3 pb-2' : 'p-4 sm:p-8 max-w-7xl mx-auto'}`}>
          <Routes>
            <Route path="/agents" element={<Agents />} />
            <Route path="/agents/:agentId/playground" element={<Playground onPlaygroundHeader={setPlaygroundHeader} />} />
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

