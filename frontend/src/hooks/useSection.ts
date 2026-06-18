// src/hooks/useSection.ts
import { useState, useEffect } from 'react';
import { updateSection, fetchSections } from '../api/sections';
import { fetchSectionHistory, SectionHistory } from '../api/sections';
import { useStore } from '../context/StoreContext';

export const useSection = (autoLoad = true) => {
  //const { dispatch } = useStore();
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const loadSections = async (setLoader: boolean = true) => {
    if (setLoader) {
      setLoading(true);
    }
    setError(null);
    try {
      await fetchSections();
      //dispatch({ type: 'SET_SECTION', payload: data });
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleUpdate = async (section: any, sectionID: string) => {
    setError(null);
    try {
      await updateSection(section, sectionID);
      loadSections(false);
    } catch (err: any) {
      setError(err.message);
    }
  };

  useEffect(() => {
    if (autoLoad) {
      loadSections();
    }
  }, [autoLoad]);

  return { loading, error, loadSections, handleUpdate };
};

export const useSectionUpdate = () => {
  const { dispatch } = useStore();
  const [loading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const handleUpdate = async (section: any, sectionID: string, updateUsingHistory: boolean = false) => {
    setError(null);
    try {
      debugger
      let sectionData = await updateSection(section, sectionID, updateUsingHistory);
      if (sectionData && sectionData.length > 0) {
        sectionData.forEach(data => {
          dispatch({ type: 'SET_SECTION_DATA', payload: data });
        });
      }
      return sectionData;
    } catch (err: any) {
      setError(err.message);
      throw err;
    }
  };
  
  return { loading, error, handleUpdate };
};

// New hook to fetch and manage section history
export const useSectionHistory = (
  sectionID: string | null,
  autoLoad = true
) => {
  const { dispatch } = useStore();
  const [history, setHistory] = useState<SectionHistory[]>([]);
  const [loadingHistory, setLoadingHistory] = useState<boolean>(false);
  const [historyError, setHistoryError] = useState<string | null>(null);

  const loadHistory = async (setLoader: boolean = true) => {
    if (!sectionID) {
      setHistoryError('Missing sectionID');
      return;
    }
    if (setLoader) setLoadingHistory(true);
    setHistoryError(null);

    try {
      const data = await fetchSectionHistory(sectionID);
      setHistory(data);
      dispatch({ type: 'SET_SECTION_HISTORY', payload: {sectionID: sectionID, history: data} });
    } catch (err: any) {
      setHistoryError(err.message);
    } finally {
      setLoadingHistory(false);
    }
  };

  useEffect(() => {
    if (autoLoad && sectionID) {
      loadHistory();
    }
  }, [autoLoad, sectionID]);

  return { history, loadingHistory, historyError, loadHistory };
};
