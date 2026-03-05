import React from 'react';
import DataViewer from './DataViewer';
import { SplitPane } from "@rexxars/react-split-pane";

import "./Main.css";
import PdfComponent from './PdfComponent';

interface MainProps {
}

const Main: React.FC<MainProps> = () => {

  return (
    <div style={MainStyle}>
      <SplitPane split="vertical" defaultSize="50%" {...({ children: null } as any)}>
        <PdfComponent></PdfComponent>
            <DataViewer></DataViewer>
      </SplitPane>

    </div>
  );
};

// Inline styles for simplicity
const MainStyle: React.CSSProperties = {
    display: 'flex',
    flexDirection: 'column',
    height: '100%'
};
export default Main;
