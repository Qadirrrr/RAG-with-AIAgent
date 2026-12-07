import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useParams, Link } from 'react-router-dom';
import { Bot, Plus, MessageSquare, Files, History } from 'lucide-react';
import apiService, { apiError } from '../services/api';
import { useWorkspace } from '../context/WorkspaceContext';
import ChatMessage from '../components/ChatMessage';
import ChatInput from '../components/ChatInput';
import { Spinner, ErrorBox, EmptyState } from '../components/ui';

export default function Playground() {
  const { agentId } = useParams();
  const { selectedId } = useWorkspace();

  const [agent, setAgent]               = useState(null);
  const [activeConvId, setActiveConvId]  = useState(null);   // currently open conversation
  const [prevConvId, setPrevConvId]     = useState(null);   // conversation before the current one
  const [messages, setMessages]          = useState([]);
  const [loading, setLoading]            = useState(true);
  const [sending, setSending]            = useState(false);
  const [error, setError]                = useState(null);
  const endRef = useRef(null);

  // Active conversation id is remembered per agent so a closed chat reopens
  // where the user left off.
  const convStorageKey = `rag_active_conv_${agentId}`;
  const persistActiveConv = (id) => {
    try {
      if (id) localStorage.setItem(convStorageKey, String(id));
      else localStorage.removeItem(convStorageKey);
    } catch (_) { /* storage unavailable: history still works in-memory */ }
  };
  const readStoredConvId = () => {
    try { return localStorage.getItem(convStorageKey); } catch (_) { return null; }
  };

  // Previous conversation id is remembered per agent so starting a new
  // chat never makes the chat before it unreachable.
  const prevStorageKey = `rag_prev_conv_${agentId}`;
  const persistPrevConv = (id) => {
    try {
      if (id) localStorage.setItem(prevStorageKey, String(id));
      else localStorage.removeItem(prevStorageKey);
    } catch (_) { /* storage unavailable: history still works in-memory */ }
  };
  const readStoredPrevConvId = () => {
    try { return localStorage.getItem(prevStorageKey); } catch (_) { return null; }
  };

  // ─── helpers ────────────────────────────────────────────────────────────────

  const makeGreeting = (a) => ({
    role: 'assistant',
    content: a?.greeting || `Hello! I am ${a?.name || 'your assistant'}. How can I help you today?`,
    timestamp: new Date().toISOString(),
  });

  // ─── load agent + last open conversation ────────────────────────────────────

  const openConversation = useCallback(async (convId, agentObj) => {
    try {
      const data = await apiService.getConversation(selectedId, agentId, convId);
      const list = data.messages || data.conversation?.messages || [];
      setActiveConvId(convId);
      persistActiveConv(convId);
      setMessages(list.length > 0 ? list : [makeGreeting(agentObj)]);
      return true;
    } catch (_) {
      // Stored conversation is gone server-side: start fresh.
      setActiveConvId(null);
      persistActiveConv(null);
      return false;
    }
  }, [selectedId, agentId]);

  const load = useCallback(async () => {
    if (!selectedId || !agentId) { setLoading(false); return; }
    setLoading(true);
    setError(null);
    try {
      const agentData = await apiService.getAgent(selectedId, agentId);
      const a = agentData.agent || agentData;
      setAgent(a);
      // Reopen the conversation this agent had open; greeting only when
      // there is genuinely no conversation to reopen.
      const storedId = readStoredConvId();
      // Remember the previous chat for the header button.
      const storedPrevId = readStoredPrevConvId();
      setPrevConvId(storedPrevId && storedPrevId !== storedId ? storedPrevId : null);
      if (storedId) {
        const ok = await openConversation(storedId, a);
        if (!ok) setMessages([makeGreeting(a)]);
      } else {
        setActiveConvId(null);
        persistActiveConv(null);
        setMessages([makeGreeting(a)]);
      }
    } catch (err) {
      setError(apiError(err, 'Could not load playground.'));
    } finally {
      setLoading(false);
    }
  }, [selectedId, agentId, openConversation]);

  useEffect(() => { load(); }, [load]);

  // Reset when agent changes
  useEffect(() => {
    setMessages([]);
    setActiveConvId(null);
    setPrevConvId(null);
  }, [selectedId, agentId]);

  // Auto-scroll
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [messages, sending]);

  // ─── actions ────────────────────────────────────────────────────────────────

  const startNew = () => {
    // Save the chat we are leaving first: starting a new chat never
    // deletes or loses the previous one.
    if (activeConvId) {
      setPrevConvId(activeConvId);
      persistPrevConv(activeConvId);
    }
    setActiveConvId(null);
    persistActiveConv(null);
    setMessages(agent ? [makeGreeting(agent)] : []);
    setError(null);
  };

  // Go back to the previous chat. The chat we leave becomes the new
  // "previous", so the button toggles between the two chats.
  const goToPrevious = async () => {
    if (!prevConvId) return;
    const currentId = activeConvId;
    const ok = await openConversation(prevConvId, agent);
    if (ok) {
      const nextPrev = currentId && currentId !== prevConvId ? currentId : null;
      setPrevConvId(nextPrev);
      persistPrevConv(nextPrev);
    } else {
      // Stored previous chat is gone server-side: drop it.
      setPrevConvId(null);
      persistPrevConv(null);
    }
  };

  const send = async (text) => {
    setError(null);
    const userMsg = { role: 'user', content: text, timestamp: new Date().toISOString() };
    setMessages((prev) => [...prev, userMsg]);
    setSending(true);
    try {
      const data = await apiService.chatWithAgent(selectedId, agentId, {
        message: text,
        conversation_id: activeConvId,
      });

      // Set / update conversation id from response
      if (data.conversation_id) {
        setActiveConvId(data.conversation_id);
        persistActiveConv(data.conversation_id);
      }

      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: data.response || data.answer || 'No response returned.',
          sources: data.sources || [],
          timestamp: new Date().toISOString(),
        },
      ]);
    } catch (err) {
      const isTimeout =
        err.code === 'ECONNABORTED' || (err.message || '').toLowerCase().includes('timeout');
      const friendlyMsg = isTimeout
        ? 'The assistant is taking longer than expected. Please try again in a moment.'
        : apiError(err, 'Something went wrong. Please try again.');
      setError(friendlyMsg);
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', content: friendlyMsg, timestamp: new Date().toISOString() },
      ]);
    } finally {
      setSending(false);
    }
  };

  // ─── render ─────────────────────────────────────────────────────────────────

  if (loading) return <Spinner label="Loading playground..." />;
  if (!selectedId)
    return (
      <EmptyState
        icon={Bot}
        title="No project selected"
        text="Select a project from the sidebar to test a chatbot."
      />
    );

  const isNewChat = !activeConvId;
  const showCenteredGreeting = isNewChat && messages.length <= 1;

  return (
    <div className="flex flex-col gap-4 h-full">

      {/* ── Header ── */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-11 h-11 rounded-xl bg-teal-50 text-teal-600 flex items-center justify-center">
            <Bot className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-xl font-extrabold text-slate-900">
              {agent?.name || 'Agent Playground'}
            </h2>
            <p className="text-xs text-slate-500">
              {[agent?.provider, agent?.model && `/ ${agent.model}`, agent?.language && `/ ${agent.language}`]
                .filter(Boolean)
                .join(' ')}
            </p>
          </div>
        </div>

        <div className="flex gap-2">
          <Link
            to={`/agents/${agentId}/knowledge`}
            className="inline-flex items-center gap-2 bg-white border border-slate-200 text-slate-700 font-semibold px-3.5 py-2 rounded-xl text-sm hover:bg-slate-50 transition-colors"
          >
            <Files className="w-4 h-4" /> Knowledge
          </Link>
          {prevConvId && prevConvId !== activeConvId && (
            <button
              onClick={goToPrevious}
              className="inline-flex items-center gap-2 bg-teal-700 hover:bg-teal-800 text-white font-semibold px-3.5 py-2 rounded-xl text-sm transition-colors"
            >
              <History className="w-4 h-4" /> Previous chat
            </button>
          )}
          <button
            onClick={startNew}
            className="inline-flex items-center gap-2 bg-teal-700 hover:bg-teal-800 text-white font-semibold px-3.5 py-2 rounded-xl text-sm transition-colors"
          >
            <Plus className="w-4 h-4" /> New conversation
          </button>
        </div>
      </div>

      <ErrorBox message={error} onRetry={load} />

      {/* ── Chat panel: one full-width chat ── */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden flex flex-col h-[calc(100dvh-13rem)] min-h-[420px] lg:h-[calc(100vh-10.5rem)] lg:min-h-[480px]">

        {/* Chat header strip */}
        <div className="px-5 py-3 border-b border-slate-100 flex items-center gap-2 bg-slate-50/60">
          <MessageSquare className="w-4 h-4 text-teal-600" />
          <span className="text-sm font-semibold text-slate-700">
            {isNewChat ? 'New conversation' : (agent?.name || 'Chat')}
          </span>
          {!isNewChat && (
            <span className="ml-auto text-xs text-slate-400">
              {messages.length} messages
            </span>
          )}
        </div>

        {/* Messages */}
        <div className={`flex-1 overflow-y-auto p-4 sm:p-6 ${showCenteredGreeting ? 'flex flex-col justify-center' : 'space-y-4'}`}>
          {showCenteredGreeting ? (
            <div className="max-w-lg w-full mx-auto space-y-3">
              {messages.map((m, i) => (
                <ChatMessage key={i} message={m} />
              ))}
              <p className="text-center text-xs text-slate-400">
                Ask about your uploaded knowledge to see how this chatbot answers.
              </p>
            </div>
          ) : (
            <>
              {messages.map((m, i) => (
                <ChatMessage key={i} message={m} />
              ))}
            </>
          )}

          {/* Typing indicator */}
          {sending && (
            <div className="flex justify-start py-2" aria-label="Loading">
              <div className="bg-slate-50 border border-slate-200/80 rounded-2xl px-4 py-3 flex items-center space-x-1.5">
                <div className="w-2 h-2 rounded-full bg-teal-500 animate-bounce" />
                <div className="w-2 h-2 rounded-full bg-teal-500 animate-bounce [animation-delay:-.3s]" />
                <div className="w-2 h-2 rounded-full bg-teal-500 animate-bounce [animation-delay:-.5s]" />
              </div>
            </div>
          )}
          <div ref={endRef} />
        </div>

        {/* Input */}
        <ChatInput onSendMessage={send} isLoading={sending} />
      </div>
    </div>
  );
}
