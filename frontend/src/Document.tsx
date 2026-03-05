// Document.tsx
import { useParams } from 'react-router-dom';
import { useEffect, useCallback } from 'react';
import Header from './components/Header';
import Main from './components/Main';
import 'antd/dist/reset.css';
import './Document.css';
import { useDocument } from './hooks/useDocument';

const Document = () => {
  const { id } = useParams<{ id: string }>();
  const { loadDocument, loading, error } = useDocument();

  // Wrap loadDocument so it has a stable identity for the listener cleanup
  const reload = useCallback(() => {
    if (id) {
      loadDocument(id);
    }
  }, [id, loadDocument]);

  // Initial load whenever `id` changes
  useEffect(() => {
    reload();
  }, [reload]);

  // Listen for child-triggered reloads
  useEffect(() => {
    window.addEventListener('reloadDocument', reload);
    return () => {
      window.removeEventListener('reloadDocument', reload);
    };
  }, [reload]);

  return (
    <>
      <div className="sidebar" />
      <div className="mainContent">
        <div className="header">
          <Header />
        </div>
        <div className="mainInner">
          {loading && <p>Loading...</p>}
          {error   && <p>Error: {error}</p>}
          <Main />
        </div>
      </div>
    </>
  );
};

export default Document;
