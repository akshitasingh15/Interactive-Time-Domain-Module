import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import { SessionProvider } from './context/SessionContext';
import { DataPage } from './pages/DataPage';
import { FeaturesPage } from './pages/FeaturesPage';
import { PreprocessPage } from './pages/PreprocessPage';

export default function App() {
  return (
    <SessionProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route index element={<DataPage />} />
            <Route path="/preprocess" element={<PreprocessPage />} />
            <Route path="/features" element={<FeaturesPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </SessionProvider>
  );
}