// src/hooks/useDocument.ts
import { useState, useCallback } from 'react';
import { fetchDocument, deleteDocument as apiDeleteDocument } from '../api/documents';
import { useStore } from '../context/StoreContext';
import { useNavigate } from 'react-router-dom';

const sectionTypeMapping: object = {
  0: "text",
  1: "title",
  2: "text",
  3: "table",
  4: "figure"
};

function extractData(sections: any) {
  const sortedSections = [...sections].sort((a, b) => a.section_number - b.section_number);
  const extractedData :any = { html: [], markdown: [], xml: [] };

  sortedSections.forEach(section => {
    if (Array.isArray(section.section_data)) {
      section.section_data.forEach((item: any) => {
        let key: "markdown" | "html" | "xml" | undefined;
        if (item.data_type === 1) key = "markdown";
        else if (item.data_type === 2) key = "html";
        else if (item.data_type === 3) key = "xml";
        if (key) {
          extractedData[key].push({
            data: item.content,
            id: section.id,
            type: (sectionTypeMapping as any)[section.type] || "text",
            sectionDataId: item.id
          });
        }
      });
    }

  });

  return extractedData;
}

export const useDocument = () => {
  const { dispatch } = useStore();
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();

  const loadDocument = useCallback(
    async (document_id: string, setLoader: boolean = true) => {
      if (setLoader) setLoading(true);
      setError(null);
      try {
        const data: any = await fetchDocument(document_id);
        dispatch({ type: "SET_HEADER_TITLE", payload: data.filename });
        const imagesData = data.images.map((image: { sections: any[] }) => ({
          ...image,
          sections: image.sections.map(
            ({
              section_data,
              ...sectionWithoutData
            }: { section_data: any; [key: string]: unknown }) =>
              sectionWithoutData
          ),
        }));
        dispatch({ type: "SET_IMAGES", payload: imagesData });
        dispatch({
          type: "SET_EXTRACTED_DATA",
          payload: extractData(data.images.flatMap((image:any) => image.sections))
        });
      } catch (err: any) {
        setError(err.message);
      } finally {
        setLoading(false);
      }
    },
    [dispatch]
  );

  const deleteDocument = useCallback(
    async (document_id: string, onSuccess?: () => void) => {
      setLoading(true);
      setError(null);
      try {
        await apiDeleteDocument(document_id);
        // Optionally clear state or navigate away:
        //dispatch({ type: "CLEAR_DOCUMENT_STATE" }); // implement this action in your reducer if desired
        if (onSuccess) {
          onSuccess();
        } else {
          // e.g., navigate back to documents list
          navigate('/documents');
        }
      } catch (err: any) {
        setError(err.message || 'Failed to delete document');
      } finally {
        setLoading(false);
      }
    },
    [dispatch, navigate]
  );

  return { loading, error, loadDocument, deleteDocument };
};
