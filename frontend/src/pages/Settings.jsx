import React, { useState, useEffect } from 'react';
import { Settings as SettingsIcon, ShieldCheck, Cpu, Database, Globe, RefreshCw, Key, CheckCircle2, AlertTriangle, MessageSquareQuote } from 'lucide-react';
import apiService from '../services/api';

const CHAT_DEFAULTS_KEY = 'rag_chat_defaults';

function loadChatDefaults() {
  try {
    const raw = localStorage.getItem(CHAT_DEFAULTS_KEY);
    if (!raw) return { showCitations: false };
    const parsed = JSON.parse(raw);
    return { showCitations: Boolean(parsed.showCitations) };
  } catch {
    return { showCitations: false };
  }
}

export default function Settings() {
  const [health, setHealth] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [chatDefaults, setChatDefaults] = useState(loadChatDefaults);
  const [defaultsSaved, setDefaultsSaved] = useState(false);

  const apiBaseUrl = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';

  useEffect(() => {
    fetchHealth();
  }, []);

  const fetchHealth = async () => {
    try {
      setLoading(true);
      setError(null);
      const data = await apiService.getHealth();
      setHealth(data);
    } catch (err) {
      setError('Cannot connect to FastAPI backend server.');
    } finally {
      setLoading(false);
    }
  };

  const updateChatDefaults = (patch) => {
    const next = { ...chatDefaults, ...patch };
    setChatDefaults(next);
    try {
      localStorage.setItem(CHAT_DEFAULTS_KEY, JSON.stringify(next));
    } catch {
      // Storage unavailable; the in-memory setting still applies for this visit.
    }
    setDefaultsSaved(true);
    window.setTimeout(() => setDefaultsSaved(false), 2000);
  };

  return (
    <div className="space-y-8 max-w-4xl animate-in fade-in duration-300">
      {/* Page Header */}
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl sm:text-2xl font-bold text-slate-800 tracking-tight">
            Settings & Configuration
          </h2>
          <p className="text-slate-500 text-sm mt-1">
            System status, AI models, and vector database configuration.
          </p>
        </div>

        <button
          onClick={fetchHealth}
          disabled={loading}
          className="inline-flex items-center space-x-2 bg-white hover:bg-slate-50 text-slate-700 font-medium px-4 py-2 rounded-xl text-sm border border-slate-200 transition-colors shadow-xs"
        >
          <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin text-teal-600' : ''}`} />
          <span>Check Status</span>
        </button>
      </div>

      {/* Chat Defaults Card */}
      <div className="bg-white rounded-2xl p-6 sm:p-8 border border-slate-200/90 shadow-xs space-y-6">
        <h3 className="text-base font-semibold text-slate-800 flex items-center space-x-2.5">
          <MessageSquareQuote className="w-5 h-5 text-teal-600" />
          <span>Chat defaults</span>
          {defaultsSaved && (
            <span className="ml-auto inline-flex items-center space-x-1.5 text-xs font-semibold text-emerald-700 bg-emerald-50 px-3 py-1.5 rounded-xl border border-emerald-200">
              <CheckCircle2 className="w-3.5 h-3.5" />
              <span>Saved</span>
            </span>
          )}
        </h3>

        <label className="flex items-start gap-3 cursor-pointer">
          <input
            type="checkbox"
            className="mt-0.5 w-4 h-4 accent-teal-700 shrink-0"
            checked={chatDefaults.showCitations}
            onChange={(e) => updateChatDefaults({ showCitations: e.target.checked })}
          />
          <span>
            <span className="block text-sm font-medium text-slate-800">Show citations by default</span>
            <span className="block text-xs text-slate-500 mt-0.5">
              New chatbots will start with citations on, so answers show their document sources.
            </span>
          </span>
        </label>

        <p className="text-xs text-slate-500">
          These defaults apply to chatbots created after this change. Existing chatbots keep their own settings.
        </p>
      </div>

      {/* Backend & Environment Card */}
      <div className="bg-white rounded-2xl p-6 sm:p-8 border border-slate-200/90 shadow-xs space-y-6">
        <h3 className="text-base font-semibold text-slate-800 flex items-center space-x-2.5">
          <Globe className="w-5 h-5 text-teal-600" />
          <span>Backend Connection</span>
        </h3>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div className="p-4 rounded-2xl bg-slate-50 border border-slate-100">
            <span className="text-xs text-slate-400 block mb-1">API Base URL</span>
            <span className="font-mono text-sm font-semibold text-slate-800">{apiBaseUrl}</span>
          </div>

          <div className="p-4 rounded-2xl bg-slate-50 border border-slate-100 flex items-center justify-between">
            <div>
              <span className="text-xs text-slate-400 block mb-1">FastAPI Server</span>
              <span className={`text-sm font-semibold ${health ? 'text-emerald-700' : 'text-rose-700'}`}>
                {health ? 'Online & Healthy' : 'Offline / Unreachable'}
              </span>
            </div>
            <span className={`w-3 h-3 rounded-full ${health ? 'bg-emerald-500 animate-pulse' : 'bg-rose-500'}`} />
          </div>
        </div>
      </div>

      {/* AI Model Configuration Card */}
      <div className="bg-white rounded-2xl p-6 sm:p-8 border border-slate-200/90 shadow-xs space-y-6">
        <h3 className="text-base font-semibold text-slate-800 flex items-center space-x-2.5">
          <Cpu className="w-5 h-5 text-teal-600" />
          <span>AI Model Configuration</span>
        </h3>

        <div className="space-y-4">
          <div className="flex items-center justify-between p-4 rounded-2xl bg-slate-50 border border-slate-100">
            <div>
              <p className="text-sm font-medium text-slate-800">Active AI Provider</p>
              <p className="text-xs text-slate-500 mt-0.5">Powers LLM reasoning and semantic vector embeddings</p>
            </div>
            <span className="font-mono text-xs font-bold uppercase text-teal-700 bg-teal-50 border border-teal-200/60 px-3 py-1.5 rounded-xl">
              Ollama (self-hosted)
            </span>
          </div>

          <div className="flex items-center justify-between p-4 rounded-2xl bg-slate-50 border border-slate-100">
            <div>
              <p className="text-sm font-medium text-slate-800">Language Model (LLM)</p>
              <p className="text-xs text-slate-500 mt-0.5">Powers the LangChain AI Agent reasoner</p>
            </div>
            <span className="font-mono text-xs font-bold text-teal-700 bg-teal-50 border border-teal-200/60 px-3 py-1.5 rounded-xl">
              {health?.model || 'qwen2.5:7b'}
            </span>
          </div>

          <div className="flex items-center justify-between p-4 rounded-2xl bg-slate-50 border border-slate-100">
            <div>
              <p className="text-sm font-medium text-slate-800">Embedding Model</p>
              <p className="text-xs text-slate-500 mt-0.5">Converts document chunks into ChromaDB vectors</p>
            </div>
            <span className="font-mono text-xs font-bold text-slate-700 bg-slate-100 border border-slate-200 px-3 py-1.5 rounded-xl">
              {health?.embedding_model || 'bge-m3'}
            </span>
          </div>

          <div className="flex items-center justify-between p-4 rounded-2xl bg-slate-50 border border-slate-100">
            <div>
              <p className="text-sm font-medium text-slate-800">Ollama Service Status</p>
              <p className="text-xs text-slate-500 mt-0.5">Runs on this server, no API key needed. Set OLLAMA_BASE_URL in backend/.env if it runs elsewhere.</p>
            </div>
            <div className="flex items-center space-x-2">
              {health?.ollama_reachable ? (
                <span className="inline-flex items-center space-x-1.5 text-xs font-semibold text-emerald-700 bg-emerald-50 px-3 py-1.5 rounded-xl border border-emerald-200">
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  <span>Running</span>
                </span>
              ) : (
                <span className="inline-flex items-center space-x-1.5 text-xs font-semibold text-amber-700 bg-amber-50 px-3 py-1.5 rounded-xl border border-amber-200">
                  <AlertTriangle className="w-3.5 h-3.5" />
                  <span>Not reachable</span>
                </span>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Vector Store Configuration */}
      <div className="bg-white rounded-2xl p-6 sm:p-8 border border-slate-200/90 shadow-xs space-y-6">
        <h3 className="text-base font-semibold text-slate-800 flex items-center space-x-2.5">
          <Database className="w-5 h-5 text-teal-600" />
          <span>Vector Database</span>
        </h3>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div className="p-4 rounded-2xl bg-slate-50 border border-slate-100">
            <span className="text-xs text-slate-400 block mb-1">Engine</span>
            <span className="text-sm font-semibold text-slate-800">ChromaDB Persistent Store</span>
          </div>

          <div className="p-4 rounded-2xl bg-slate-50 border border-slate-100">
            <span className="text-xs text-slate-400 block mb-1">Chroma Connection</span>
            <span className={`text-sm font-semibold ${health?.chroma_status === 'connected' ? 'text-emerald-700' : 'text-slate-600'}`}>
              {health?.chroma_status || 'Checking...'}
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
