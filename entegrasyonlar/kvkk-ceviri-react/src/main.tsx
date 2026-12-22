import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import './index.css';
import KVKKCeviriPanel from './components/KVKKCeviriPanel';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <main className="min-h-screen bg-gray-100 flex items-start justify-center p-4 sm:p-10">
      <KVKKCeviriPanel />
    </main>
  </StrictMode>,
);
