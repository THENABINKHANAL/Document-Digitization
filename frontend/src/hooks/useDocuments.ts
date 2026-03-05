// src/hooks/useDocuments.ts
import { useState, useEffect } from 'react';
import { fetchDocuments, uploadDocument } from '../api/documents';
import { useStore } from '../context/StoreContext';

export const useDocuments = (autoLoad = true) => {
  const { dispatch } = useStore();
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const loadDocuments = async (setLoader: Boolean = true) => {
    if (setLoader){
      setLoading(true);
    }
    setError(null);
    try {
      const data = await fetchDocuments();
      dispatch({ type: "SET_DOCUMENTS", payload: data }); 
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleUpload = async (document: File) => {
    //setLoading(true);
    setError(null);
    try {
      await uploadDocument(document);
      // update state accordingly
      loadDocuments(false)
    } catch (err: any) {
      setError(err.message);
    } finally {
      //setLoading(false);
    }
  };

  useEffect(() => {
    if (autoLoad) {
      loadDocuments();
    }
  }, [autoLoad]);

  return { loading, error, loadDocuments, handleUpload };
};
