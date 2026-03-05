import React, { useEffect, useRef } from 'react';
import { useStore } from '../context/StoreContext';
import ZoomableComponent from './ZoomableComponent';
import {IMAGE_BASE_URL} from '../config.ts'
import './PdfComponent.css';

interface PdfComponentProps {}

const bboxTypeMapping = {
    0: "text",
    1: "title",
    2: "text",
    3: "table",
    4: "figure",
  };

  
const PdfComponent: React.FC<PdfComponentProps> = () => {
  const { state, dispatch } = useStore();
  const { images: imageList = [], activeEditingDataId } = state;

  // Ref to check if the active change came from this component.
  const componentTriggeredRef = useRef(false);

  // Check if element is in viewport
  const isInViewport = (el: Element) => {
    const rect = el.getBoundingClientRect();
    return rect.top >= 0 && rect.bottom <= window.innerHeight;
  };

  // Effect to scroll the overlay into view if needed when activeEditingDataId changes.
  useEffect(() => {
    // Skip if the change was triggered by this component.
    if (componentTriggeredRef.current) {
      componentTriggeredRef.current = false;
      return;
    }

    if (activeEditingDataId !== null) {
      // Find the overlay element by using the data-id attribute.
      const overlayEl = document.querySelector(
        `.overlayItem[data-id="${activeEditingDataId}"]`
      );
      if (overlayEl && !isInViewport(overlayEl)) {
        overlayEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    }
  }, [activeEditingDataId]);

  return (
    <div style={PdfComponentStyle} className="pdfComp">
      <ZoomableComponent>
        <div style={wrapperStyle}>
          {imageList.map((img: any, index: number) => (
            <div style={imgWrapperStyle} key={index}>
              <img
                src={`${IMAGE_BASE_URL}/media/images/${img.id}.png`}
                /*src={`${img.src}`}*/
                alt={`Image ${index}`}
                style={{ display: 'block', width: '100%', marginBottom: '10px' }}
              />
              <div style={overlayHolderStyle}>
                {img.sections?.map((bbox: any) => (
                  <div
                    className={`overlayItem ${(bboxTypeMapping as any)[bbox.type]}Overlay ${
                      bbox.id === activeEditingDataId ? 'isActive' : ''
                    }`}
                    // Add a data attribute to easily find the element later.
                    data-id={bbox.id}
                    key={bbox.id}
                    style={{
                      width: (bbox.width) * 100 + '%',
                      top: (bbox.top) * 100 + '%',
                      left: (bbox.left) * 100 + '%',
                      height: (bbox.height) * 100 + '%',
                    }}
                    onClick={() => {
                      // Mark that this change was triggered by this component.
                      componentTriggeredRef.current = true;
                      dispatch({
                        type: 'SET_ACTIVE_EDITING_DATA_ID',
                        payload:
                          bbox.id !== activeEditingDataId ? bbox.id : null,
                      });
                    }}
                  ></div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </ZoomableComponent>
    </div>
  );
};

const PdfComponentStyle: React.CSSProperties = {
  width: '100%',
  height: '100%',
};

const wrapperStyle: React.CSSProperties = {
  margin: '0 auto',
};

const imgWrapperStyle: React.CSSProperties = {
  position: 'relative',
  display: 'fit-content',
};

const overlayHolderStyle: React.CSSProperties = {
  position: 'absolute',
  width: '100%',
  height: '100%',
  top: '0',
  left: '0',
};

export default PdfComponent;
