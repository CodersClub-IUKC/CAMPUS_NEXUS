import '@fontsource-variable/red-hat-display';
import '@fontsource-variable/red-hat-text';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { Provider } from 'react-redux';
import { createBrowserRouter, RouterProvider } from 'react-router-dom';
import { makeStore } from './api';
import { App } from './App';
import './styles.css';

const router = createBrowserRouter([{ path: '*', element: <App /> }], { basename: '/staff' });

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Provider store={makeStore()}>
      <RouterProvider router={router} />
    </Provider>
  </StrictMode>,
);
