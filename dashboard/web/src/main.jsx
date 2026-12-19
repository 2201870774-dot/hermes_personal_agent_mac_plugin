import React from 'react';
import { createRoot } from 'react-dom/client';
import './index.css';
import App from './App';
import PetModeView from './views/PetModeView';

if (window.matchMedia?.('(prefers-color-scheme: dark)').matches) {
  document.documentElement.classList.add('dark');
}

const RootComponent = window.__pelianePetMode ? PetModeView : App;

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <RootComponent />
  </React.StrictMode>
);
