import React, { createContext, useReducer, useContext, ReactNode } from 'react';

interface ExtractedData {
  xml: object[];
  html: object[];
  markdown: object[];
}

interface State {
  headerTitle: string;
  images: object[];
  viewedDataType: 'xml' | 'html' | 'markdown';
  extractedData: ExtractedData;
  activeEditingDataId: string | null,
  activeSetterIsPDFViewer: boolean,
  documents: object[] | null,
  previousSaves: object,
  sectionHistory: object
}

const initialState: State = {
  headerTitle: "Loading...",
  images: [],
  viewedDataType: 'html', // default view type
  extractedData: {
    xml: [],
    markdown: [],
    html: []
  },
  activeEditingDataId: null,
  activeSetterIsPDFViewer: false,
  documents: [],
  previousSaves: {},
  sectionHistory: {}
};

type Action = 
  { type: "SET_HEADER_TITLE"; payload: any }
  | { type: "SET_IMAGES"; payload: object[] }
  | { type: "SET_VIEWED_DATA_TYPE"; payload: any }
  | { type: "SET_EXTRACTED_DATA"; payload: ExtractedData }
  | { type: "SET_ACTIVE_EDITING_DATA_ID"; payload: string | null }
  | { type: "SET_DOCUMENTS"; payload: object[] }
  | { type: "SET_SECTION_DATA"; payload: any }
  | { type: "SET_SECTION_HISTORY"; payload: any };

const StoreContext = createContext<{
  state: State;
  dispatch: React.Dispatch<Action>;
} | undefined>(undefined);

function storeReducer(state: State, action: Action): State {
  switch (action.type) {
    case "SET_HEADER_TITLE":
      return { ...state, headerTitle: action.payload };
    case "SET_IMAGES":
      return { ...state, images: action.payload };
    case "SET_VIEWED_DATA_TYPE":
      return { ...state, viewedDataType: action.payload };
    case "SET_EXTRACTED_DATA":
      return { ...state, extractedData: action.payload };
    case "SET_ACTIVE_EDITING_DATA_ID":
        return { ...state, activeEditingDataId: action.payload };
    case "SET_DOCUMENTS":
        return { ...state, documents: action.payload };
    case "SET_SECTION_DATA": {
          const { data_type, sectionID, content } = action.payload;
          const dataTypeKey = data_type === 2 ? "html" : data_type === 1 ? "markdown" : "xml";
        
          const updatedSections = state.extractedData[dataTypeKey].map(section => {
            if ((section as any).id === sectionID) {
              return { ...section, data: content };
            }
            return section;
          });
        
          const updatedExtractedData = {
            ...state.extractedData,
            [dataTypeKey]: updatedSections
          };
        
          return {
            ...state,
            extractedData: updatedExtractedData
          };
        }

      case "SET_SECTION_HISTORY": {
        const { sectionID, history } = action.payload;
        //             ↑ declared here
        (state.sectionHistory as any)[sectionID] = history;
        return { ...state };
      }

    default:
      return state;
  }
}

export const StoreProvider: React.FC<{ children: ReactNode }> = ({ children }) => {
  const [state, dispatch] = useReducer(storeReducer, initialState);
  return (
    <StoreContext.Provider value={{ state, dispatch }}>
      {children}
    </StoreContext.Provider>
  );
};

export function useStore() {
  const context = useContext(StoreContext);
  if (!context) {
    throw new Error("useStore must be used within a StoreProvider");
  }
  return context;
}
