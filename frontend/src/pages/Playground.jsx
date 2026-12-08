import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useParams } from 'react-router-dom';
import { Bot, Plus, MessageSquare, Trash2, ChevronRight } from 'lucide-react';
import apiService, { apiError } from '../services/api';
import { useWorkspace } from '../context/WorkspaceContext';
import ChatMessage from '../components/ChatMessage';
import ChatInput from '../components/ChatInput';
import { Spinner, ErrorBox, EmptyState, Modal, btnSecondary } from '../components/ui';

export default function Playground({ onPlaygroundHeader }) {
  const { agentId } = useParams();
  const { selectedId } = useWorkspace();

  const [agent, setAgent]               = useState(null);
  const [activeConvId, setActiveConvId]  = useState(null);   // currently open conversation
  const [messages, setMessages]          = useState([]);
  const [loading, setLoading]            = useState(true);
  const [sending, setSending]            = useState(false);
  const [error, setError]                = useState(null);
  const [conversations, setConversations] = useState([]);    // all saved chats, newest first
  const [convError, setConvError]        = useState(null);
  const [suggestions, setSuggestions]    = useState([]);     // questions built from this agent's documents
  const [deleteTarget, setDeleteTarget]  = useState(null);   // conversation awaiting delete confirm
  const [deleting, setDeleting]          = useState(false);
  const endRef = useRef(null);
  const streamSeq = useRef(0); // guards a stream against a newer send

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

  // ─── helpers ────────────────────────────────────────────────────────────────

  const makeGreeting = (a) => ({
    role: 'assistant',
    content: a?.greeting || `Hello! I am ${a?.name || 'your assistant'}. How can I help you today?`,
    timestamp: new Date().toISOString(),
  });

  // Title for a list item: the saved title, or the first user message when
  // the title is empty or generic.
  const convTitle = (c) => {
    const t = (c?.title || '').trim();
    if (t && t.toLowerCase() !== 'new conversation') return t;
    const first = (c?.first_message || '').trim();
    if (first) return first.length > 40 ? `${first.slice(0, 40)}...` : first;
    return 'New conversation';
  };

  // One short muted line under the title: message count and date.
  const convMeta = (c) => {
    const parts = [];
    const count = c?.message_count;
    if (typeof count === 'number') parts.push(`${count} message${count === 1 ? '' : 's'}`);
    const stamp = c?.updated_at || c?.created_at;
    if (stamp) {
      const d = new Date(stamp);
      if (!Number.isNaN(d.getTime())) {
        parts.push(d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' }));
      }
    }
    return parts.join(' · ');
  };

  // ─── load agent + conversation list + last open conversation ────────────────

  const loadConversations = useCallback(async () => {
    if (!selectedId || !agentId) return;
    try {
      const list = await apiService.getConversations(selectedId, agentId);
      setConversations(Array.isArray(list) ? list : []);
      setConvError(null);
    } catch (_) {
      // Non-blocking: the chat itself keeps working without the list.
      setConvError('Could not load previous conversations.');
    }
  }, [selectedId, agentId]);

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
      // Report the chatbot's name to the top bar (Navbar shows it there
      // with the Knowledge button).
      onPlaygroundHeader?.({ name: a?.name || '', agentId });
      loadConversations();
      // Reopen the conversation this agent had open; greeting only when
      // there is genuinely no conversation to reopen.
      const storedId = readStoredConvId();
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
  }, [selectedId, agentId, openConversation, loadConversations, onPlaygroundHeader]);

  useEffect(() => { load(); }, [load]);

  // Clear the top-bar agent header when leaving the Playground.
  useEffect(() => () => { onPlaygroundHeader?.(null); }, [onPlaygroundHeader]);

  // Reset when agent changes
  useEffect(() => {
    setMessages([]);
    setActiveConvId(null);
    setSuggestions([]);
  }, [selectedId, agentId]);

  // Auto-scroll
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [messages, sending]);

  // Suggested questions: only for a new/empty chat, hidden silently on error.
  useEffect(() => {
    if (!selectedId || !agentId || activeConvId || messages.length > 1) return;
    let cancelled = false;
    apiService.getSuggestedQuestions(selectedId, agentId)
      .then((data) => {
        if (!cancelled) setSuggestions(Array.isArray(data?.questions) ? data.questions : []);
      })
      .catch(() => { /* no suggestions: chips simply stay hidden */ });
    return () => { cancelled = true; };
  }, [selectedId, agentId, activeConvId, messages.length]);

  // ─── actions ────────────────────────────────────────────────────────────────

  const startNew = () => {
    // Nothing is deleted: the previous chat stays saved server-side and
    // remains in the list below.
    setActiveConvId(null);
    persistActiveConv(null);
    setMessages(agent ? [makeGreeting(agent)] : []);
    setError(null);
    loadConversations();
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await apiService.deleteConversation(selectedId, agentId, deleteTarget.id);
      setConversations((prev) => prev.filter((c) => c.id !== deleteTarget.id));
      if (deleteTarget.id === activeConvId) {
        setActiveConvId(null);
        persistActiveConv(null);
        setMessages(agent ? [makeGreeting(agent)] : []);
      }
      setDeleteTarget(null);
    } catch (err) {
      setError(apiError(err, 'Could not delete conversation.'));
      setDeleteTarget(null);
    } finally {
      setDeleting(false);
    }
  };

  const send = async (text) => {
    setError(null);
    const wasNew = !activeConvId;
    const userMsg = { role: 'user', content: text, timestamp: new Date().toISOString() };
    setMessages((prev) => [...prev, userMsg]);
    setSending(true);
    // Stream the answer: the typing indicator shows only until the first
    // token arrives, then the growing answer replaces it. streamSeq guards
    // against a newer send stealing this stream's tokens.
    const mySeq = ++streamSeq.current;
    let firstToken = false;
    try {
      const data = await apiService.streamChatWithAgent(selectedId, agentId, {
        message: text,
        conversation_id: activeConvId,
      }, (token) => {
        if (streamSeq.current !== mySeq) return;
        if (!firstToken) {
          firstToken = true;
          setSending(false);
          setMessages((prev) => [...prev, {
            role: 'assistant',
            content: token,
            streaming: true,
            timestamp: new Date().toISOString(),
          }]);
          return;
        }
        setMessages((prev) => {
          const next = [...prev];
          const last = next[next.length - 1];
          if (last && last.streaming) {
            next[next.length - 1] = { ...last, content: (last.content || '') + token };
          }
          return next;
        });
      });

      if (streamSeq.current !== mySeq) return;

      // Set / update conversation id from the done event
      if (data.conversation_id) {
        setActiveConvId(data.conversation_id);
        persistActiveConv(data.conversation_id);
        // A brand-new chat was just created: show it in the list at once.
        if (wasNew) loadConversations();
      }

      // Stream finished: mark the answer complete (empty stream = no answer).
      setMessages((prev) => {
        const next = [...prev];
        const last = next[next.length - 1];
        if (last && last.streaming) {
          next[next.length - 1] = {
            ...last,
            streaming: false,
            content: last.content || 'No response returned.',
          };
        }
        return next;
      });
    } catch (err) {
      if (streamSeq.current !== mySeq) return;
      const isTimeout =
        err.code === 'ECONNABORTED' || (err.message || '').toLowerCase().includes('timeout');
      const friendlyMsg = isTimeout
        ? 'The assistant is taking longer than expected. Please try again in a moment.'
        : apiError(err, 'Something went wrong. Please try again.');
      setError(friendlyMsg);
      setMessages((prev) => {
        const next = [...prev];
        const last = next[next.length - 1];
        if (last && last.streaming) {
          // Replace the partial streamed answer with the error.
          next[next.length - 1] = { ...last, streaming: false, content: friendlyMsg };
        } else {
          next.push({ role: 'assistant', content: friendlyMsg, timestamp: new Date().toISOString() });
        }
        return next;
      });
    } finally {
      if (streamSeq.current === mySeq) setSending(false);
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

      <ErrorBox message={error} onRetry={load} />

      <div className="grid gap-4 lg:grid-cols-[20rem_minmax(0,1fr)] items-start">

        {/* ── Conversations panel: every saved chat, newest first ── */}
        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-100 flex items-center gap-2">
            <MessageSquare className="w-4 h-4 text-teal-600" />
            <span className="text-sm font-semibold text-slate-700">Conversations</span>
          </div>
          <div className="p-3">
            <button
              onClick={startNew}
              className="w-full inline-flex items-center justify-between gap-2 bg-teal-50 text-teal-700 font-semibold px-3.5 py-2.5 rounded-xl text-sm hover:bg-teal-100 transition-colors"
            >
              <span className="inline-flex items-center gap-2">
                <Plus className="w-4 h-4" /> New chat
              </span>
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
          <div className="px-3 pb-3 max-h-48 overflow-y-auto lg:max-h-[55vh]">
            {convError && (
              <p className="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2 mb-2">
                {convError}
              </p>
            )}
            {conversations.length === 0 ? (
              <p className="text-xs text-slate-400 text-center py-4">
                No previous conversations yet.
              </p>
            ) : (
              <ul className="space-y-1">
                {conversations.map((c) => (
                  <li key={c.id}>
                    <div
                      role="button"
                      tabIndex={0}
                      onClick={() => openConversation(c.id, agent)}
                      onKeyDown={(e) => { if (e.key === 'Enter') openConversation(c.id, agent); }}
                      className={`group flex items-start gap-2 rounded-xl border px-3 py-2.5 cursor-pointer transition-colors ${
                        activeConvId === c.id
                          ? 'bg-teal-50 border-teal-200'
                          : 'border-transparent hover:bg-slate-50'
                      }`}
                    >
                      <div className="min-w-0 flex-1">
                        <p className="text-sm font-medium text-slate-800 truncate">
                          {convTitle(c)}
                        </p>
                        {convMeta(c) && (
                          <p className="text-xs text-slate-400 mt-0.5">{convMeta(c)}</p>
                        )}
                      </div>
                      <button
                        onClick={(e) => { e.stopPropagation(); setDeleteTarget(c); }}
                        className="shrink-0 p-1 rounded-lg text-slate-400 opacity-60 hover:opacity-100 hover:bg-rose-50 hover:text-rose-600 transition-colors"
                        aria-label={`Delete conversation ${convTitle(c)}`}
                        title="Delete conversation"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        {/* ── Chat panel ── */}
        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden flex flex-col h-[calc(100dvh-9.5rem)] min-h-[420px] lg:h-[calc(100vh-9rem)] lg:min-h-[500px]">

          {/* Chat header strip */}
          <div className="px-4 py-2.5 border-b border-slate-100 flex items-center gap-2 bg-slate-50/60">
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
          <div className={`flex-1 overflow-y-auto p-4 sm:p-5 ${showCenteredGreeting ? 'flex flex-col justify-center' : 'space-y-4'}`}>
            {showCenteredGreeting ? (
              <div className="max-w-lg w-full mx-auto space-y-3">
                {messages.map((m, i) => (
                  <ChatMessage key={i} message={m} />
                ))}
                <p className="text-center text-xs text-slate-400">
                  Ask a question to get started.
                </p>
                {suggestions.length > 0 && (
                  <div className="flex flex-wrap justify-center gap-2 pt-1">
                    {suggestions.map((q, i) => (
                      <button
                        key={i}
                        type="button"
                        onClick={() => send(q)}
                        disabled={sending}
                        className="text-xs font-medium text-teal-700 bg-teal-50 hover:bg-teal-100 border border-teal-200 rounded-full px-3 py-1.5 transition-colors disabled:opacity-60"
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                )}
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

      {/* ── Delete confirmation ── */}
      {deleteTarget && (
        <Modal title="Delete conversation" onClose={() => { if (!deleting) setDeleteTarget(null); }}>
          <p className="text-sm text-slate-600">
            Delete &ldquo;{convTitle(deleteTarget)}&rdquo;? This cannot be undone.
          </p>
          <div className="flex justify-end gap-2 mt-6">
            <button
              onClick={() => setDeleteTarget(null)}
              disabled={deleting}
              className={btnSecondary}
            >
              Cancel
            </button>
            <button
              onClick={confirmDelete}
              disabled={deleting}
              className="inline-flex items-center justify-center gap-2 bg-rose-600 hover:bg-rose-700 text-white font-semibold px-4 py-2.5 rounded-xl text-sm transition-colors disabled:opacity-60"
            >
              Delete
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}

