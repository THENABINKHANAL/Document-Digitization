import React, { useEffect, useRef } from 'react';
import { useStore } from '../context/StoreContext';
import CodeEditor from './CodeEditorComponent';
import "./DataViewer.css";
import HTMLDataViewerElem from './HTMLDataViewerElem';

interface DataViewerProps {}

const DataViewer: React.FC<DataViewerProps> = () => {
  const { state, dispatch } = useStore();
  const { activeEditingDataId, viewedDataType, extractedData } = state;

  // Used to scroll to and track the active editing section.
  const curActiveEditingDataIdRef = useRef<string | null>(activeEditingDataId);
  const htmlDataRefs = useRef<Record<string, HTMLDivElement | null>>({});

  useEffect(() => {
    if (curActiveEditingDataIdRef.current !== activeEditingDataId) {
      if (curActiveEditingDataIdRef.current) {
        const prevElement = htmlDataRefs.current[curActiveEditingDataIdRef.current];
        if (prevElement && document.activeElement === prevElement) {
          prevElement.blur();
        }
      }
      curActiveEditingDataIdRef.current = activeEditingDataId;
      if (activeEditingDataId != null) {
        const newActiveElement = htmlDataRefs.current[activeEditingDataId];
        if (newActiveElement) {
          newActiveElement.scrollIntoView({
            behavior: 'smooth',
            block: 'center',
            inline: 'nearest',
          });
          (newActiveElement.querySelector(".htmlDataContent") as any)?.focus();
        }
      }
    }
  }, [activeEditingDataId]);

  // Helper to register the DOM node for a given section.
  const registerRef = (id: string, el: HTMLDivElement | null) => {
    htmlDataRefs.current[id] = el;
  };

  const renderDataComponent = () => {
    switch (viewedDataType) {
      case 'html':
        return (
          <>
            {extractedData.html.map((htmlData: any) => (
              <HTMLDataViewerElem
                key={htmlData.id}
                htmlData={htmlData}
                isActive={htmlData.id === curActiveEditingDataIdRef.current}
                activeEditingDataId={activeEditingDataId}
                dispatch={dispatch}
                viewedDataType={viewedDataType}
                registerRef={registerRef}
              />
            ))}
          </>
        );
      case 'markdown':
        return <CodeEditor readonly={false} language="md" value={extractedData.markdown.reduce((acc, x) => acc + (x as any).data, "")} />;
      case 'xml':
        return <CodeEditor readonly={false} language="xml" value={extractedData.xml.reduce((acc, x) => acc + (x as any).data, "")} />;
      default:
        return <div>No data available</div>;
    }
  };

  return <div className='dataViewerWrapper' style={dataViewerStyle}>{renderDataComponent()}</div>;
};

const dataViewerStyle: React.CSSProperties = {
  display: 'flex',
  flexDirection: 'column',
  height: '100%',
  padding: '10px',
  overflow: 'auto',
  position: 'absolute',
  width: '-webkit-fill-available'
};

export default DataViewer;
