import React, { useState, useEffect, useCallback } from 'react';
import { User as UserIcon, ShieldCheck, CalendarDays, FolderKanban, Bot, FileText, KeyRound, CheckCircle2, Loader2 } from 'lucide-react';
import apiService, { apiError } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { Spinner, ErrorBox, inputCls, labelCls, btnPrimary } from '../components/ui';

function initialsFromEmail(email) {
  const local = String(email || '').split('@')[0] || 'U';
  const parts = local.split(/[._-]+/).filter(Boolean);
  if (parts.length > 1) return (parts[0][0] + parts[1][0]).toUpperCase();
  return local.slice(0, 2).toUpperCase();
}

function formatDate(value) {
  if (!value) return 'Not available';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return 'Not available';
  return d.toLocaleDateString(undefined, { year: 'numeric', month: 'long', day: 'numeric' });
}

export default function Profile() {
  const { user: authUser } = useAuth();
  const [profile, setProfile] = useState(null);
  const [workspaces, setWorkspaces] = useState([]);
  const [agentCount, setAgentCount] = useState(null);
  const [docCount, setDocCount] = useState(null);
  const [countsLoading, setCountsLoading] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [pwError, setPwError] = useState(null);
  const [pwSuccess, setPwSuccess] = useState(null);
  const [pwSaving, setPwSaving] = useState(false);

  const loadCounts = useCallback(async (wsList) => {
    if (!wsList || wsList.length === 0) {
      setAgentCount(0);
      setDocCount(0);
      return;
    }
    setCountsLoading(true);
    let agents = 0;
    let docs = 0;
    for (const ws of wsList) {
      try {
        const list = await apiService.getAgents(ws.id);
        agents += list.length;
        for (const agent of list) {
          try {
            const d = await apiService.getAgentDocuments(ws.id, agent.id);
            docs += d.length;
          } catch {
            // Count as 0 for this chatbot if its documents cannot be loaded.
          }
        }
      } catch {
        // Count as 0 for this workspace if its chatbots cannot be loaded.
      }
    }
    setAgentCount(agents);
    setDocCount(docs);
    setCountsLoading(false);
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const data = await apiService.getMe();
      setProfile(data.user || null);
      const wsList = Array.isArray(data.workspaces) ? data.workspaces : [];
      setWorkspaces(wsList);
      await loadCounts(wsList);
    } catch (err) {
      setLoadError(apiError(err, 'Could not load your profile from the server. Showing the signed in account instead.'));
      setAgentCount(0);
      setDocCount(0);
    } finally {
      setLoading(false);
    }
  }, [loadCounts]);

  useEffect(() => { load(); }, [load]);

  const user = profile || authUser;

  const changePassword = async (e) => {
    e.preventDefault();
    setPwError(null);
    setPwSuccess(null);
    if (newPassword.length < 8) {
      setPwError('New password must be at least 8 characters.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setPwError('New passwords do not match.');
      return;
    }
    setPwSaving(true);
    try {
      await apiService.changePassword({ current_password: currentPassword, new_password: newPassword });
      setPwSuccess('Password changed successfully.');
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
    } catch (err) {
      setPwError(apiError(err, 'Could not change password.'));
    } finally {
      setPwSaving(false);
    }
  };

  if (loading) return <Spinner label="Loading profile..." />;

  const isActive = user?.is_active !== false;

  return (
    <div className="space-y-6 max-w-4xl animate-in fade-in duration-300">
      <div>
        <h2 className="text-xl sm:text-2xl font-bold text-slate-800 tracking-tight">Profile</h2>
        <p className="text-slate-500 text-sm mt-1">Your account, workspaces and usage at a glance.</p>
      </div>

      <ErrorBox message={loadError} onRetry={load} />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Account card */}
        <div className="bg-white rounded-2xl p-6 sm:p-8 border border-slate-200/90 shadow-xs space-y-6">
          <h3 className="text-base font-semibold text-slate-800 flex items-center space-x-2.5">
            <UserIcon className="w-5 h-5 text-teal-600" />
            <span>Account</span>
          </h3>
          <div className="flex items-center gap-4">
            <div className="w-16 h-16 rounded-full bg-teal-700 text-white flex items-center justify-center text-xl font-bold shrink-0">
              {initialsFromEmail(user?.email)}
            </div>
            <div className="min-w-0">
              <p className="font-semibold text-slate-800 break-all">{user?.email || 'Unknown account'}</p>
              <span className={`inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1 rounded-full mt-1.5 ${user?.is_super_admin ? 'bg-teal-50 text-teal-700 border border-teal-200/60' : 'bg-slate-100 text-slate-600 border border-slate-200'}`}>
                <ShieldCheck className="w-3.5 h-3.5" />
                {user?.is_super_admin ? 'Super Admin' : 'User'}
              </span>
            </div>
          </div>
          <div className="space-y-3">
            <div className="flex items-center justify-between p-3 rounded-xl bg-slate-50 border border-slate-100">
              <span className="text-xs text-slate-500 flex items-center gap-2">
                <CalendarDays className="w-4 h-4 text-slate-400" /> Member since
              </span>
              <span className="text-sm font-medium text-slate-800">{formatDate(user?.created_at)}</span>
            </div>
            <div className="flex items-center justify-between p-3 rounded-xl bg-slate-50 border border-slate-100">
              <span className="text-xs text-slate-500">Account status</span>
              <span className={`text-xs font-semibold px-2.5 py-1 rounded-full ${isActive ? 'bg-emerald-50 text-emerald-700' : 'bg-rose-50 text-rose-700'}`}>
                {isActive ? 'Active' : 'Disabled'}
              </span>
            </div>
          </div>
        </div>

        {/* Usage card */}
        <div className="bg-white rounded-2xl p-6 sm:p-8 border border-slate-200/90 shadow-xs space-y-6">
          <h3 className="text-base font-semibold text-slate-800 flex items-center space-x-2.5">
            <Bot className="w-5 h-5 text-teal-600" />
            <span>Usage</span>
          </h3>
          <div className="grid grid-cols-3 gap-3">
            <div className="p-4 rounded-2xl bg-slate-50 border border-slate-100 text-center">
              <Bot className="w-5 h-5 mx-auto text-teal-600 mb-1.5" />
              <p className="text-xl font-bold text-slate-800">{countsLoading || agentCount === null ? '...' : agentCount}</p>
              <p className="text-xs text-slate-500 mt-0.5">Chatbots</p>
            </div>
            <div className="p-4 rounded-2xl bg-slate-50 border border-slate-100 text-center">
              <FileText className="w-5 h-5 mx-auto text-teal-600 mb-1.5" />
              <p className="text-xl font-bold text-slate-800">{countsLoading || docCount === null ? '...' : docCount}</p>
              <p className="text-xs text-slate-500 mt-0.5">Documents</p>
            </div>
            <div className="p-4 rounded-2xl bg-slate-50 border border-slate-100 text-center">
              <FolderKanban className="w-5 h-5 mx-auto text-teal-600 mb-1.5" />
              <p className="text-xl font-bold text-slate-800">{workspaces.length}</p>
              <p className="text-xs text-slate-500 mt-0.5">Workspaces</p>
            </div>
          </div>
          <p className="text-xs text-slate-500">Counts cover all of your workspaces.</p>
        </div>

        {/* Workspaces card */}
        <div className="bg-white rounded-2xl p-6 sm:p-8 border border-slate-200/90 shadow-xs space-y-6">
          <h3 className="text-base font-semibold text-slate-800 flex items-center space-x-2.5">
            <FolderKanban className="w-5 h-5 text-teal-600" />
            <span>Workspaces</span>
          </h3>
          {workspaces.length === 0 ? (
            <p className="text-sm text-slate-500">No workspaces yet.</p>
          ) : (
            <div className="space-y-3">
              {workspaces.map((ws) => (
                <div key={ws.id} className="flex items-center justify-between p-3 rounded-xl bg-slate-50 border border-slate-100">
                  <span className="text-sm font-medium text-slate-800 truncate">{ws.name}</span>
                  <span className="text-xs text-slate-500 shrink-0 ml-3">{formatDate(ws.created_at)}</span>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Change password card */}
        <div className="bg-white rounded-2xl p-6 sm:p-8 border border-slate-200/90 shadow-xs space-y-6">
          <h3 className="text-base font-semibold text-slate-800 flex items-center space-x-2.5">
            <KeyRound className="w-5 h-5 text-teal-600" />
            <span>Change password</span>
          </h3>
          <form onSubmit={changePassword} className="space-y-4">
            <div>
              <label className={labelCls} htmlFor="current-password">Current password</label>
              <input
                id="current-password"
                type="password"
                className={inputCls}
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                autoComplete="current-password"
                required
              />
            </div>
            <div>
              <label className={labelCls} htmlFor="new-password">New password</label>
              <input
                id="new-password"
                type="password"
                className={inputCls}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                autoComplete="new-password"
                required
              />
              <p className="text-xs text-slate-500 mt-1">At least 8 characters.</p>
            </div>
            <div>
              <label className={labelCls} htmlFor="confirm-password">Confirm new password</label>
              <input
                id="confirm-password"
                type="password"
                className={inputCls}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                autoComplete="new-password"
                required
              />
            </div>
            {pwError && <p className="text-sm text-rose-600 font-medium">{pwError}</p>}
            {pwSuccess && (
              <p className="text-sm font-medium text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-xl px-3.5 py-2.5 flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 shrink-0" /> {pwSuccess}
              </p>
            )}
            <button type="submit" disabled={pwSaving} className={btnPrimary}>
              {pwSaving ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" /> Saving...
                </>
              ) : (
                'Change password'
              )}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
