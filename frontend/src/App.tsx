import { Spin } from 'antd';
import type { ReactElement } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { AuthProvider, useAuth } from './auth/AuthContext';
import AppLayout from './components/AppLayout';
import CandidateDetailPage from './pages/CandidateDetailPage';
import CandidatesPage from './pages/CandidatesPage';
import LoginPage from './pages/LoginPage';
import SchedulePage from './pages/SchedulePage';
import StationsPage from './pages/StationsPage';

function booting() {
  return (
    <div className="page-loading">
      <Spin size="large" />
      <div className="page-loading-text">正在校验登录状态…</div>
    </div>
  );
}

function RequireAuth({ children }: { children: ReactElement }) {
  const { employee, loading } = useAuth();
  const location = useLocation();
  if (loading) return booting();
  if (!employee) {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: `${location.pathname}${location.search}` }}
      />
    );
  }
  return children;
}

function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <AppLayout />
          </RequireAuth>
        }
      >
        <Route path="/candidates" element={<CandidatesPage />} />
        <Route path="/candidates/:id" element={<CandidateDetailPage />} />
        <Route path="/schedule" element={<SchedulePage />} />
        <Route path="/stations" element={<StationsPage />} />
      </Route>
      <Route path="/" element={<Navigate to="/candidates" replace />} />
      <Route path="*" element={<Navigate to="/candidates" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </AuthProvider>
  );
}
