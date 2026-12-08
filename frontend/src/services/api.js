import axios from 'axios';

const rawBase = import.meta.env.VITE_API_BASE_URL || '';
export const API_BASE_URL = (typeof window !== 'undefined' && window.location.hostname !== 'localhost' && (!rawBase || rawBase.includes('localhost')))
  ? ''
  : (rawBase || 'http://localhost:8000');
export const TOKEN_KEY = 'rag_access_token';
export const WORKSPACE_KEY = 'rag_workspace_id';

export function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: { 'Content-Type': 'application/json' },
  timeout: 180000,
});

apiClient.interceptors.request.use((config) => {
  const token = getToken();
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

let onUnauthorized = null;
export function setUnauthorizedHandler(fn) { onUnauthorized = fn; }

apiClient.interceptors.response.use(
  (res) => res,
  (err) => {
    if (err?.response?.status === 401 && onUnauthorized) onUnauthorized();
    return Promise.reject(err);
  }
);

export function normalizeList(data, keys = []) {
  if (Array.isArray(data)) return data;
  if (data && typeof data === 'object') {
    for (const k of keys) if (Array.isArray(data[k])) return data[k];
    if (Array.isArray(data.items)) return data.items;
    if (Array.isArray(data.results)) return data.results;
  }
  return [];
}

export function apiError(err, fallback = 'Request failed. Please try again.') {
  return err?.response?.data?.detail || err?.response?.data?.message || err?.message || fallback;
}



export const apiService = {
  // Legacy health and stats
  getHealth: async () => (await apiClient.get('/api/health')).data,
  // Chat models actually pulled on the self-hosted Ollama server.
  getOllamaModels: async () => (await apiClient.get('/api/ollama/models')).data,
  getStats: async () => (await apiClient.get('/api/stats')).data,
  getDocuments: async () => (await apiClient.get('/api/documents')).data,
  uploadDocument: async (file, onUploadProgress) => {
    const formData = new FormData();
    formData.append('file', file);
    const res = await apiClient.post('/api/documents/upload', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      onUploadProgress,
    });
    return res.data;
  },
  deleteDocument: async (documentId) => (await apiClient.delete(`/api/documents/${documentId}`)).data,
  // Auth
  signup: async (payload) => (await apiClient.post('/api/auth/signup', payload)).data,
  login: async (payload) => (await apiClient.post('/api/auth/login', payload)).data,
  getMe: async () => (await apiClient.get('/api/auth/me')).data,
  changePassword: async (payload) => (await apiClient.post('/api/auth/change-password', payload)).data,

  // Workspaces
  getWorkspaces: async () => normalizeList((await apiClient.get('/api/workspaces')).data, ['workspaces']),
  createWorkspace: async (payload) => (await apiClient.post('/api/workspaces', payload)).data,
  deleteWorkspace: async (id) => (await apiClient.delete(`/api/workspaces/${id}`)).data,
  getWorkspace: async (id) => (await apiClient.get(`/api/workspaces/${id}`)).data,

  // Agents
  getAgents: async (ws) => normalizeList((await apiClient.get(`/api/workspaces/${ws}/agents`)).data, ['agents']),
  createAgent: async (ws, payload) => (await apiClient.post(`/api/workspaces/${ws}/agents`, payload)).data,
  updateAgent: async (ws, id, payload) => (await apiClient.patch(`/api/workspaces/${ws}/agents/${id}`, payload)).data,
  deleteAgent: async (ws, id) => (await apiClient.delete(`/api/workspaces/${ws}/agents/${id}`)).data,
  toggleAgentActive: async (ws, id) => (await apiClient.post(`/api/workspaces/${ws}/agents/${id}/toggle-active`)).data,
  getAgent: async (ws, id) => (await apiClient.get(`/api/workspaces/${ws}/agents/${id}`)).data,

  // Agent documents and knowledge
  getAgentDocuments: async (ws, agentId) => normalizeList((await apiClient.get(`/api/workspaces/${ws}/agents/${agentId}/documents`)).data, ['documents']),
  uploadAgentDocument: async (ws, agentId, file, onUploadProgress) => {
    const formData = new FormData();
    formData.append('file', file);
    const res = await apiClient.post(`/api/workspaces/${ws}/agents/${agentId}/documents`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      onUploadProgress,
    });
    return res.data;
  },
  addAgentDocumentUrl: async (ws, agentId, url, type) => (await apiClient.post(`/api/workspaces/${ws}/agents/${agentId}/documents/url`, { url, type: type || 'url' })).data,
  deleteAgentDocument: async (ws, agentId, docId) => (await apiClient.delete(`/api/workspaces/${ws}/agents/${agentId}/documents/${docId}`)).data,

  // Agent chat and conversations (agent-scoped)
  chatWithAgent: async (ws, agentId, payload) => (await apiClient.post(`/api/workspaces/${ws}/agents/${agentId}/chat`, payload)).data,
  // Streaming chat: tokens arrive as SSE `data: {"token": "..."}` events,
  // ending with `data: {"done": true, ...}`. onToken fires per token; the
  // done payload is returned. fetch is used (not axios) so the
  // ReadableStream can be read as tokens arrive. The non-streaming
  // chatWithAgent above is kept intact for API users.
  streamChatWithAgent: async (ws, agentId, payload, onToken) => {
    const res = await fetch(`${API_BASE_URL}/api/workspaces/${ws}/agents/${agentId}/chat/stream`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(getToken() ? { Authorization: `Bearer ${getToken()}` } : {}),
      },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const text = await res.text().catch(() => '');
      let detail = '';
      try { detail = JSON.parse(text).detail || ''; } catch { /* not JSON */ }
      const err = new Error(detail || text || `Stream failed (${res.status})`);
      err.response = { status: res.status, data: { detail: err.message } };
      throw err;
    }
    if (!res.body) throw new Error('Streaming is not supported by this browser.');
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let donePayload = null;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let idx;
      while ((idx = buffer.indexOf('\n\n')) !== -1) {
        const rawEvent = buffer.slice(0, idx);
        buffer = buffer.slice(idx + 2);
        const line = rawEvent.split('\n').find((l) => l.startsWith('data:'));
        if (!line) continue;
        let data;
        try { data = JSON.parse(line.slice(5).trim()); } catch { continue; }
        if (data.done) donePayload = data;
        else if (typeof data.token === 'string') onToken(data.token);
      }
    }
    return donePayload || {};
  },
  getConversations: async (ws, agentId) => normalizeList((await apiClient.get(`/api/workspaces/${ws}/agents/${agentId}/conversations`)).data, ['conversations']),
  getConversation: async (ws, agentId, id) => (await apiClient.get(`/api/workspaces/${ws}/agents/${agentId}/conversations/${id}`)).data,
  deleteConversation: async (ws, agentId, id) => (await apiClient.delete(`/api/workspaces/${ws}/agents/${agentId}/conversations/${id}`)).data,
  getSuggestedQuestions: async (ws, agentId) => (await apiClient.get(`/api/workspaces/${ws}/agents/${agentId}/suggested-questions`)).data,
  getLeads: async (ws, agentId) => normalizeList((await apiClient.get(`/api/workspaces/${ws}/agents/${agentId}/leads`)).data, ['leads']),

  // API keys
  getApiKeys: async (ws, agentId) => normalizeList((await apiClient.get(`/api/workspaces/${ws}/agents/${agentId}/api-keys`)).data, ['api_keys', 'keys']),
  createApiKey: async (ws, agentId, payload) => (await apiClient.post(`/api/workspaces/${ws}/agents/${agentId}/api-keys`, payload)).data,
  revealApiKey: async (ws, agentId, keyId) => (await apiClient.get(`/api/workspaces/${ws}/agents/${agentId}/api-keys/${keyId}/reveal`)).data,
  deleteApiKey: async (ws, agentId, keyId) => (await apiClient.delete(`/api/workspaces/${ws}/agents/${agentId}/api-keys/${keyId}`)).data,
};

export default apiService;
export { apiClient };
