import React, { useState, useEffect, useRef } from 'react';
import { Routes, Route, Navigate, useLocation } from 'react-router-dom';
import Sidebar from './components/Sidebar';
import Navbar from './components/Navbar';
import Agents from './pages/Agents';
import Playground from './pages/Playground';
import Knowledge from './pages/Knowledge';
import Integrations from './pages/Integrations';
import Settings from './pages/Settings';
import Profile from './pages/Profile';
import apiService from './services/api';
import { AuthProvider } from './context/AuthContext';
import { WorkspaceProvider } from './context/WorkspaceContext';

const routeTitles = {
  '/': 'AI Chatbots',
  '/agents': 'AI Chatbots',
  '/integrations': 'Integrations & API Script',
  '/settings': 'System Settings',
  '/profile': 'Profile',
};

function Shell() {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [isOnline, setIsOnline] = useState(false);
  const location = useLocation();
  const prevIsPlaygroundRef = useRef(null);

  // Auto-collapse the sidebar on the Agent Playground, auto-expand elsewhere.
  // The rule only runs when the playground-ness of the route changes (or on
  // first load), so a manual toggle is not overridden until the next route change.
  useEffect(() => {
    const isPlayground = location.pathname.includes('/playground');
    if (prevIsPlaygroundRef.current === null || prevIsPlaygroundRef.current !== isPlayground) {
      setSidebarCollapsed(isPlayground);
    }
    prevIsPlaygroundRef.current = isPlayground;
  }, [location.pathname]);

  useEffect(() => {
    const checkHealth = async () => {
      try {
        const data = await apiService.getHealth();
        setIsOnline(data?.status === 'healthy');
      } catch { setIsOnline(false); }
    };
    checkHealth();
    const interval = setInterval(checkHealth, 15000);
    return () => clearInterval(interval);
  }, []);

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
          isOnline={isOnline}
        />
        <main className="flex-1 p-4 sm:p-8 max-w-7xl w-full mx-auto">
          <Routes>
            <Route path="/" element={<Agents />} />
            <Route path="/agents" element={<Agents />} />
            <Route path="/agents/:agentId/playground" element={<Playground />} />
            <Route path="/agents/:agentId/knowledge" element={<Knowledge />} />
            <Route path="/integrations" element={<Integrations />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/profile" element={<Profile />} />
            <Route path="*" element={<Navigate to="/" replace />} />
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
        <Shell />
      </WorkspaceProvider>
    </AuthProvider>
  );
}
