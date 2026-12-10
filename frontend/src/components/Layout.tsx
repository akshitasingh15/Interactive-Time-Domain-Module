import { useEffect } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { api } from '../api';
import { useSession } from '../context/SessionContext';
import { CompareDrawer } from './CompareDrawer';

const ROUTE_KEY = 'eeg_last_route';

export function Layout() {
  const { sessionId, metadata, clearSession, setCompareOpen, restoring } = useSession();
  const loc = useLocation();
  const navigate = useNavigate();
  const hasSession = Boolean(sessionId && metadata);

  useEffect(() => {
    sessionStorage.setItem(ROUTE_KEY, loc.pathname);
  }, [loc.pathname]);

  useEffect(() => {
    if (restoring || !sessionId) return;
    const saved = sessionStorage.getItem(ROUTE_KEY);
    if (saved && saved !== '/' && loc.pathname === '/') {
      navigate(saved, { replace: true });
    }
  }, [restoring, sessionId, loc.pathname, navigate]);

  const endSession = async () => {
    if (sessionId) await api.deleteSession(sessionId);
    clearSession();
  };

  return (
    <div className="app-shell">
      <header className="app-header">
        <h1 className="app-title">EEG preprocessing explorer</h1>
        <nav className="stepper" aria-label="Workflow">
          <NavLink to="/" end className={({ isActive }) => (isActive ? 'active' : '')}>
            Data
          </NavLink>
          <NavLink
            to="/preprocess"
            className={({ isActive }) => (isActive ? 'active' : hasSession ? '' : 'disabled')}
            onClick={(e) => {
              if (!hasSession) e.preventDefault();
            }}
          >
            Preprocess
          </NavLink>
          <NavLink
            to="/features"
            className={({ isActive }) => (isActive ? 'active' : hasSession ? '' : 'disabled')}
            onClick={(e) => {
              if (!hasSession) e.preventDefault();
            }}
          >
            Features
          </NavLink>
        </nav>
        <div className="header-actions">
          {metadata ? (
            <span style={{ fontSize: '0.85rem', color: 'var(--muted)' }}>{metadata.filename}</span>
          ) : null}
          <button type="button" className="btn" disabled={!hasSession} onClick={() => setCompareOpen(true)}>
            Compare electrodes
          </button>
          <button type="button" className="btn btn-danger" disabled={!sessionId} onClick={() => void endSession()}>
            Delete my data
          </button>
        </div>
      </header>
      <main className="app-main">
        {!hasSession && loc.pathname !== '/' ? (
          <div className="empty-state">Load data on the Data page to continue.</div>
        ) : (
          <Outlet />
        )}
      </main>
      <CompareDrawer />
    </div>
  );
}