import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { Layout } from './components/Layout';
import { Spinner } from './components/ui';
import { useAuth } from './context/AuthContext';
import { DashboardPage } from './pages/DashboardPage';
import { LoginPage, RegisterPage } from './pages/LoginPage';
import { NotFoundPage } from './pages/NotFoundPage';
import { AudioAnalyzerPage } from './pages/AudioAnalyzerPage';
import { VideoAnalyzerPage } from './pages/VideoAnalyzerPage';
import { RealtimePage } from './pages/RealtimePage';
import { VerificationPage } from './pages/VerificationPage';
import { ReportsPage } from './pages/ReportsPage';
import { SettingsPage } from './pages/SettingsPage';
import { ForgotPasswordPage, ResetPasswordPage, VerifyEmailPage, VerifyPendingPage } from './pages/AccountPages';
import { AdminPage } from './pages/AdminPage';

function ProtectedRoute() {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <div className="flex flex-col items-center gap-3">
          <Spinner className="h-6 w-6" />
          <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-slate-500">Restoring secure session</p>
        </div>
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace state={{ from: location }} />;
  return <Layout />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/verify-email" element={<VerifyEmailPage />} />
      <Route path="/verify-email/pending" element={<VerifyPendingPage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route element={<ProtectedRoute />}>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/audio" element={<AudioAnalyzerPage />} />
        <Route path="/video" element={<VideoAnalyzerPage />} />
        <Route path="/realtime" element={<RealtimePage />} />
        <Route path="/verification" element={<VerificationPage />} />
        <Route path="/reports" element={<ReportsPage />} />
        <Route path="/reports/:reportId" element={<ReportsPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/admin" element={<AdminPage />} />
        {/* Removed pages. Old links go to the page that now owns the capability. */}
        <Route path="/history" element={<Navigate to="/?history=1" replace />} />
        <Route path="/evidence" element={<Navigate to="/" replace />} />
        <Route path="/models" element={<Navigate to="/settings?tab=models" replace />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
