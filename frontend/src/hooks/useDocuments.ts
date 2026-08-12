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
      const sortedData = [...data].sort((a, b) => {
      const aIsUserStudy = a.filename?.startsWith("User Study Test Case ");
      const bIsUserStudy = b.filename?.startsWith("User Study Test Case ");

      if (aIsUserStudy && !bIsUserStudy) return 1;
      if (!aIsUserStudy && bIsUserStudy) return -1;
      return 0; // keep current order for all other cases
    });

      dispatch({ type: "SET_DOCUMENTS", payload: sortedData }); 
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleUpload = async (document: File, uploadInstruction = '') => {
    //setLoading(true);
    setError(null);
    try {
      await uploadDocument(document, uploadInstruction);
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
