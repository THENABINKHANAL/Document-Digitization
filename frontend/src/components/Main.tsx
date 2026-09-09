import React from 'react';
import DataViewer from './DataViewer';
import { SplitPane } from "@rexxars/react-split-pane";

import "./Main.css";
import PdfComponent from './PdfComponent';

const Main: React.FC = () => {

  return (
    <div style={MainStyle} className="mainSplitPaneHost">
      <SplitPane
        split="vertical"
        defaultSize={"50%" as unknown as number}
        className="mainSplitPane"
        paneStyle={{ minHeight: 0, display: 'flex' }}
        pane1Style={{ minHeight: 0, display: 'flex' }}
        pane2Style={{ minHeight: 0, display: 'flex' }}
      >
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
    height: '100%',
    minHeight: 0,
    flex: 1
};
export default Main;
